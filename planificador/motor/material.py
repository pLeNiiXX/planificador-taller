# -*- coding: utf-8 -*-
"""Fase 2 del motor: repartir el stock por orden de prioridad y avisar de lo que falta.

Ninguna orden se queda fuera por material: entra en el plan y lo que falta se avisa, con su clase
(insuficiente, espera, sin dato, crítico, suficiente). El material se reserva por prioridad.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass

from .demanda import Demanda
from .taller import EPS, Taller


@dataclass
class Material:
    estado: dict              # pedido -> «plan» o «subcontratada»
    motivos: dict             # pedido -> textos de lo que bloquea o queda pendiente
    lineas: list              # una línea por material de cada orden, con su clase
    bloqueos: dict            # pedido -> bloqueos estructurados
    necesidad_total: dict     # material -> lo que piden entre todas las órdenes


def controla_material(dm: Demanda, tl: Taller, optimista: bool) -> Material:
    ORD, ORDEN, prod_de, dep, sin_cubrir = dm.ORD, dm.ORDEN, dm.prod_de, dm.dep, dm.sin_cubrir
    desc, ubic, stock0, st = dm.desc, dm.ubic, dm.stock0, dm.st
    necesidad_total = collections.defaultdict(float)
    for p, o in ORD.items():
        for m in o["materiales"]:
            a = m["art"].upper()
            if not (a in prod_de and a != o["art"].upper()):
                necesidad_total[a] += m["cant"]
    pool = {(a, al): st(a, al) for a in desc for al in dm.ALMACENES}
    camino = {a: float(dm.CAMINO.get(a, 0.0) or 0.0) for a in desc}

    def consume(a, als, q):
        for al in als:
            u = min(pool[(a, al)], q); pool[(a, al)] -= u; q -= u
        u = min(camino[a], q); camino[a] -= u; q -= u
        return q

    estado, motivos, lineas, bloqueos = {}, collections.defaultdict(list), [], {}
    for p in ORDEN:
        o = ORD[p]
        bloqueo, pendiente, estr = [], [], []
        for pr in sorted(dep[p]):
            if motivos.get(pr):
                bloqueo.append(f'necesita {ORD[pr]["art"]} de la orden {pr}, que tiene problemas de material')
                estr.append({"tipo": "dependencia", "pedido": pr, "art": ORD[pr]["art"]})
            elif not ORD[pr]["propias"]:
                pendiente.append(f'parte del {ORD[pr]["art"]} que necesita viene de la orden {pr}, que se hace fuera (SCT): no se sabe cuándo vuelve')
                estr.append({"tipo": "subcontratado", "pedido": pr, "art": ORD[pr]["art"]})
        for semi, uds in sin_cubrir[p].items():
            bloqueo.append(f'le faltan {uds:,.0f} uds de {semi} y ninguna orden de la carpeta las fabrica')
            estr.append({"tipo": "sin_semi", "art": semi, "uds": uds})
        if o["tras_sct"]:
            pendiente.append("tiene operaciones propias después de un paso subcontratado")
            estr.append({"tipo": "tras_sct"})
        tent = []
        for m in o["materiales"]:
            a = m["art"].upper()
            if a in prod_de and a != o["art"].upper():
                continue
            if not ubic[a]:
                tent.append({"art": a, "desc": m["desc"], "cant": m["cant"], "antes": None, "despues": None,
                             "camino": 0.0, "clase": "sin dato", "almacenes": o["almacenes"]}); continue
            disp = sum(pool[(a, al)] for al in o["almacenes"])
            falta = m["cant"] - disp
            if falta <= EPS: clase = "ok"
            elif falta <= camino[a] + EPS: clase = "llega en camino" if optimista else "espera"
            else: clase = "insuficiente"
            tent.append({"art": a, "desc": m["desc"], "cant": m["cant"], "antes": disp, "despues": disp - m["cant"],
                         "camino": camino[a], "clase": clase, "almacenes": o["almacenes"]})
        for x in tent:
            dnd = "+".join(x["almacenes"])
            if x["clase"] == "insuficiente":
                bloqueo.append(f'falta {x["art"]} {x["desc"]}: hay {x["antes"]:,.0f} en {dnd} y necesita {x["cant"]:,.0f}'
                               + (f' (en camino solo {x["camino"]:,.0f})' if x["camino"] else " y no hay nada en camino"))
                estr.append({"tipo": "insuficiente", "art": x["art"], "antes": x["antes"], "cant": x["cant"], "camino": x["camino"]})
            elif x["clase"] == "sin dato":
                bloqueo.append(f'{x["art"]} {x["desc"]}: no hay dato de stock')
                estr.append({"tipo": "sin_dato", "art": x["art"], "cant": x["cant"]})
            elif x["clase"] == "espera":
                pendiente.append(f'faltan {x["cant"] - x["antes"]:,.0f} uds de {x["art"]} {x["desc"]} que están en camino, sin fecha '
                                 f'(hay {x["antes"]:,.0f} en {dnd}, necesita {x["cant"]:,.0f})')
                estr.append({"tipo": "espera", "art": x["art"], "antes": x["antes"], "cant": x["cant"], "camino": x["camino"]})
        bloqueos[p] = estr
        estado[p] = "plan" if o["propias"] else "subcontratada"
        motivos[p] = bloqueo + pendiente
        for x in tent:
            if x["antes"] is not None:
                consume(x["art"], x["almacenes"], x["cant"])
        for x in tent:
            if x["clase"] == "ok":
                x["clase"] = "crítico" if necesidad_total[x["art"]] > stock0[x["art"]] + EPS else "suficiente"
            x["pedido"] = p; x["reserva"] = True
            lineas.append(x)
    return Material(estado, motivos, lineas, bloqueos, necesidad_total)
