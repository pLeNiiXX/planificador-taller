# -*- coding: utf-8 -*-
"""Fase 1 del motor: preparar las órdenes y decidir cuándo hace falta cada una y en qué orden van.

- Ordena los pasos de cada orden según la secuencia oficial del artículo y separa lo propio de lo subcontratado.
- Fecha de necesidad: el primer pedido de cliente que el stock ya no cubre o el día en que se acaba el stock al
  consumo medio, lo que llegue antes. Un semielaborado hereda la fecha de lo que alimenta.
- Relleno (lo que no hace falta ahora), lo último (bajo pedido sin pedido) y la prioridad final (RANK).
"""
from __future__ import annotations

import collections
import datetime
from dataclasses import dataclass

from ..modelos import Entrada
from .taller import EPS, INF, Taller

DIAS_MES = 365 / 12
HORIZ = 730
VIA_ULTIMO = "bajo pedido: el cliente no tiene pedido pendiente; va lo último del plan"


@dataclass
class Demanda:
    ORD: collections.OrderedDict      # pedido -> orden preparada (dict del motor)
    avisos: list
    ABC: dict
    STOCK: dict
    CAMINO: dict
    PEDS: dict
    ALMACENES: tuple
    prod_de: dict                     # artículo -> órdenes que lo fabrican
    usos: dict                        # semielaborado -> [(orden que lo consume, cantidad)]
    desc: dict
    ubic: dict
    stock0: dict
    urg: dict                         # pedido -> (días desde hoy en que hace falta, motivo)
    dep: dict
    sirve: dict
    de_stock: dict
    sin_cubrir: dict
    relleno: dict
    ULTIMO: set
    nivel: dict
    ORDEN: list
    RANK: dict
    bajo_pedido: object               # función orden -> bool

    def st(self, a, al):
        return float(self.STOCK.get(a, {}).get(al, 0.0) or 0.0)


def analiza_demanda(entrada: Entrada, tl: Taller) -> Demanda:
    cfg = tl.cfg
    HOY, SCT = tl.HOY, tl.SCT
    O = [o.a_motor() for o in entrada.ordenes]
    ABC = {k: a.a_motor() for k, a in entrada.articulos.items()}
    STK = entrada.stock_motor()
    SEQ = collections.defaultdict(list)
    for r in STK["secuencias"]:
        SEQ[r["Articulo"]].append((int(r["Paso"]), r["Operacion"], r["Estado"]))
    for a in SEQ:
        SEQ[a].sort()

    avisos = []
    ORD = collections.OrderedDict()
    for o in sorted(O, key=lambda o: o["pedido"]):
        ops = [dict(r) for r in o["ruta"]]
        seq = SEQ.get(o["art"])
        saltados = []
        if seq:
            # el orden de pasos es fijo; qué pasos se hacen lo dice la orden: lo que no trae, se salta
            pos = {op: k for k, (_, op, _) in enumerate(seq)}
            fuera = [r["op"] for r in ops if r["op"] not in pos]
            if fuera:
                avisos.append(f'{o["pedido"]} {o["art"]}: operaciones que no están en la secuencia oficial, al final: {fuera}')
            ops.sort(key=lambda r: (pos.get(r["op"], 999), r["pos"]))
            tiene = {r["op"] for r in ops}
            saltados = [op for _, op, _ in seq if op not in tiene]
            est = {op: e for _, op, e in seq}
            for r in ops:
                r["estado_seq"] = est.get(r["op"], "pdf")
        else:
            for r in ops:
                r["estado_seq"] = "única" if len(ops) == 1 else "pdf"
            if len(ops) > 1:
                avisos.append(f'{o["pedido"]} {o["art"]}: sin secuencia oficial, se usa el orden de la ruta')
        propias, sct, tras = [], [], []
        visto = False
        for r in ops:
            if r["recurso"] == SCT:
                sct.append(r); visto = True
            elif visto:
                tras.append(r)
            else:
                propias.append(r)
        ORD[o["pedido"]] = dict(o, ruta=ops, saltados=saltados, propias=propias, sct=sct, tras_sct=tras,
                                cli=(o["cliente_cod"] + " " + o["cliente"]).strip())

    # ---------------------------------------------------------------- materiales, stock y semielaborados
    # Stock por almacén: el del taller y el que ya está en las subcontratas; «en camino» no es stock.
    STOCK, CAMINO, PEDS = STK["stock"], STK["camino"], STK["pedidos"]
    TALLER, TERMINADO = cfg.almacen_taller, cfg.almacen_terminado
    SUBCONTRATAS = cfg.subcontratas
    ALMACENES = cfg.almacenes
    prod_de = collections.defaultdict(list)
    for p, o in ORD.items():
        prod_de[o["art"].upper()].append(p)
    usos = collections.defaultdict(list)
    desc = {}
    for p, o in ORD.items():
        for m in o["materiales"]:
            a = m["art"].upper(); desc[a] = m["desc"]
            if a in prod_de and a != o["art"].upper():
                usos[a].append((p, m["cant"]))
    ubic = {a: a in STOCK for a in desc}
    def st(a, al): return float(STOCK.get(a, {}).get(al, 0.0) or 0.0)
    stock0 = {a: sum(st(a, al) for al in ALMACENES) for a in desc}

    def almacenes_de(o):
        """De dónde tira una orden: primero de la subcontrata a la que va (el material ya está allí), luego del taller."""
        als = []
        for r in o["sct"]:
            op = r["op"].upper()
            for x in SUBCONTRATAS:
                if x.palabra.upper() in op and x.almacen not in als: als.append(x.almacen)
        return als + [TALLER]
    for o in ORD.values():
        o["almacenes"] = almacenes_de(o)

    # ---------------------------------------------------------------- cuándo hace falta cada orden
    def fechas_articulo(a, lotes):
        """Fecha en que hace falta cada orden de un artículo (en orden de pedido): cuando la demanda —los pedidos
           de cliente pendientes con su fecha, o el consumo medio si va por delante— supera el stock de producto
           terminado más lo que fabrican las órdenes anteriores. En «bajo pedido» solo cuentan los pedidos."""
        r = ABC.get(a)
        lin = [(datetime.date.fromisoformat(x["fecha"]), x["pendiente"], x) for x in PEDS.get(a, [])]
        if not r and not lin:
            return [(None, None)] * len(lotes)
        stock = float((r["stock"] if r else st(a, TERMINADO)) or 0.0)
        cm = float((r.get("cm12") or 0.0) if r else 0.0)
        bajo = bool(r) and str(r.get("clase") or "").lower().startswith("bajo")
        out, cubierto = [], stock
        for q in lotes:
            firme, ac = None, 0.0
            for f, x, z in lin:
                ac += x
                if ac > cubierto + EPS:
                    firme = (f, f'pedido de {z["cliente"].title()} para el {f:%d/%m/%Y}'); break
            cons = None
            if not bajo and cm > EPS:
                k = int(cubierto / cm * DIAS_MES) + 1
                if k <= HORIZ:
                    cons = (HOY + datetime.timedelta(days=k), f"consumo medio ({cm:,.0f} al mes)".replace(",", "."))
            cands = [c for c in (firme, cons) if c]
            out.append(min(cands, key=lambda c: c[0]) if cands else (None, None))
            cubierto += q
        return out

    propia = {}
    for a, ps in prod_de.items():
        # lotes del mismo artículo: cubren la demanda por orden; las órdenes nuevas, detrás de las del ERP
        ps = sorted(ps, key=lambda p: (ORD[p]["nueva"], p))
        for p, (f, via) in zip(ps, fechas_articulo(a, [ORD[p]["cantidad"] for p in ps])):
            propia[p] = ((f - HOY).days, via) if f else (None, None)
    # Clientes bajo pedido: su fecha solo sale de un pedido de cliente pendiente; la fecha de la orden no cuenta.
    CLIENTES_BAJO_PEDIDO = tuple(x.upper() for x in cfg.clientes_bajo_pedido)
    CLIENTE_STOCK = cfg.cliente_stock
    bajo_pedido = lambda o: any(c in (o["cli"] or "").upper() for c in CLIENTES_BAJO_PEDIDO)
    for p, o in ORD.items():
        if propia[p][0] is None and o["cli"] != CLIENTE_STOCK and not bajo_pedido(o):
            ent = datetime.datetime.strptime(o["entrega"], "%d/%m/%Y").date()
            propia[p] = ((ent - HOY).days, "fecha de la orden (cliente sin pedido pendiente)")

    val = lambda u: INF if u[0] is None else u[0]
    urg = dict(propia)
    for _ in range(12):   # la necesidad baja por la cadena de semielaborados hasta estabilizarse
        dep = collections.defaultdict(set); sirve = collections.defaultdict(set)
        de_stock = collections.defaultdict(dict); sin_cubrir = collections.defaultdict(dict)
        for semi, lista in usos.items():
            als = {al for c, _ in lista for al in ORD[c]["almacenes"]}
            s_ = sum(st(semi, al) for al in als)
            cap = {q: ORD[q]["cantidad"] for q in sorted(prod_de[semi], key=lambda q: (ORD[q]["nueva"], q))}
            for c, q in sorted(lista, key=lambda x: (val(urg[x[0]]), x[0])):
                usa = min(s_, q); s_ -= usa; resto = q - usa
                de_stock[c][semi] = usa
                for pr in cap:
                    if resto <= EPS: break
                    if cap[pr] <= EPS: continue
                    x = min(cap[pr], resto); cap[pr] -= x; resto -= x
                    dep[c].add(pr); sirve[pr].add(c)
                if resto > EPS:
                    sin_cubrir[c][semi] = resto
        nuevo = dict(urg)
        for p, o in ORD.items():
            # un semielaborado hace falta, como tarde, cuando hace falta lo que alimenta
            vs = [(val(urg[c]), c) for c in sirve[p] if urg[c][0] is not None]
            her = (min(vs)[0], f"hereda de la {min(vs)[1]}") if vs else (None, None)
            cands = [x for x in (propia[p], her) if x[0] is not None]
            nuevo[p] = min(cands, key=lambda x: x[0]) if cands else (None, None)
        if nuevo == urg:
            break
        urg = nuevo

    # lo que no hace falta: la proyección no pide nada en tres meses y no hay pedidos de cliente,
    # o es un semielaborado que ya cubre el stock / solo alimenta cosas que no hacen falta
    def sin_necesidad(a):
        r = ABC.get(a)
        if not r or (r.get("pedv") or 0) > 0 or PEDS.get(a): return False
        nec = [r.get(k) for k in ("nec1", "nec2", "nec3")]
        return all(x is not None for x in nec) and all(x <= 0 for x in nec)
    relleno = {}
    for _ in range(12):
        for p, o in ORD.items():
            a = o["art"].upper()
            if a in ABC: relleno[p] = sin_necesidad(a)
            elif sirve[p]: relleno[p] = all(relleno.get(c, False) for c in sirve[p])
            else: relleno[p] = urg[p][0] is None

    # lo último del plan: bajo pedido sin pedido de cliente, y los semielaborados que solo sirven a eso
    ULTIMO = {p for p, o in ORD.items() if bajo_pedido(o) and urg[p][0] is None}
    for _ in range(12):
        ULTIMO |= {p for p in ORD if sirve[p] and urg[p][0] is None and all(c in ULTIMO for c in sirve[p])}
    for p in ULTIMO:
        urg[p] = (None, VIA_ULTIMO); relleno[p] = True

    nivel = {p: 0 for p in ORD}
    for _ in range(12):
        for p in ORD:
            if sirve[p]:
                nivel[p] = max(nivel[p], 1 + max(nivel[c] for c in sirve[p]))
    ORDEN = sorted(ORD, key=lambda p: (p in ULTIMO, relleno[p], val(urg[p]), -nivel[p], p))
    RANK = {p: k + 1 for k, p in enumerate(ORDEN)}

    return Demanda(ORD=ORD, avisos=avisos, ABC=ABC, STOCK=STOCK, CAMINO=CAMINO, PEDS=PEDS, ALMACENES=ALMACENES,
                   prod_de=prod_de, usos=usos, desc=desc, ubic=ubic, stock0=stock0, urg=urg, dep=dep, sirve=sirve,
                   de_stock=de_stock, sin_cubrir=sin_cubrir, relleno=relleno, ULTIMO=ULTIMO, nivel=nivel,
                   ORDEN=ORDEN, RANK=RANK, bajo_pedido=bajo_pedido)
