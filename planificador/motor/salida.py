# -*- coding: utf-8 -*-
"""Fase 7 del motor: el plan como diccionario serializable (lo que se guarda en salida/plan.json) y su resumen."""
from __future__ import annotations

import collections
import datetime

from .busqueda import Solucion
from .problema import Problema


def construye_plan(pb: Problema, sol: Solucion, optimista: bool, nuevas: set = frozenset()) -> dict:
    tl, dm, mt, cfg = pb.tl, pb.dm, pb.mt, pb.tl.cfg
    res, T, ORD, ORDEN, RANK = sol.res, pb.T, dm.ORD, dm.ORDEN, dm.RANK
    PERSONAS, CAPS, NP, FIJA = tl.PERSONAS, tl.CAPS, tl.NP, pb.FIJA
    desc, st, urg = dm.desc, dm.st, dm.urg
    MEJOR = sol.parametros
    plan = res["plan"]

    DIAS = tl.dias_laborables(max(res["span"], 1))
    salida = {
        "stock0": dm.stock0, "ubic": dm.ubic, "desc_mat": desc, "necesidad_total": mt.necesidad_total,
        "stock_alm": {a: {al: st(a, al) for al in dm.ALMACENES if st(a, al)} for a in desc},
        "camino": {a: float(dm.CAMINO.get(a, 0.0) or 0.0) for a in desc},
        "escenario": "optimista" if optimista else "prudente",
        "parametros": {"personas": [[n, c] for (n, _), c in zip(PERSONAS, CAPS)], "tramos": {n: tr for n, tr in PERSONAS},
                       "hora_inicio": tl.HORA_INICIO, "taller": cfg.nombre,
                       "operarios": {m: [PERSONAS[q][0] for q in sorted(qs)] for m, qs in tl.OPERARIOS.items()},
                       "excepcion_maquina": tl.EXCEPCION_MAQ, "turno_maquina": tl.TURNA,
                       "festivos": sorted(x.isoformat() for x in tl.FESTIVOS),
                       "fijas": [[t["pedido"], t["k"], PERSONAS[FIJA[t["id"]]][0]] for t in T if t["id"] in FIJA],
                       "ultimo": sorted(dm.ULTIMO), "clientes_bajo_pedido": list(cfg.clientes_bajo_pedido),
                       "factor": tl.FACTOR, "dia": tl.DIA, "min_tarea": tl.MIN_TAREA, "min_sentada": tl.MIN_SENTADA,
                       "min_arranque": tl.MIN_ARRANQUE, "max_dias": tl.MAX_DIAS, "inicio": tl.INICIO.isoformat(),
                       "hoy": tl.HOY.isoformat(), "centros": sorted(tl.CENTROS), "intentos": sol.intentos,
                       "semilla": sol.semilla,
                       "reparto": {"propias": MEJOR[6], "mira": MEJOR[7], "llena": MEJOR[8], "pri_op": sorted(MEJOR[1])}},
        "dias": [x.isoformat() for x in DIAS], "span": res["span"], "span_nec": res["span_nec"], "llenos": res["llenos"],
        "cuello": pb.CUELLO, "carga_maq": dict(pb.carga_maq),
        "ordenes": [], "tareas": [], "lineas": mt.lineas, "avisos": dm.avisos,
    }
    for p in ORDEN:
        o = ORD[p]
        salida["ordenes"].append({
            "pedido": p, "ot": o["ot"], "rank": RANK[p], "art": o["art"], "desc": o["desc"], "cant": o["cantidad"], "ud": o["ud"],
            "cli": o["cli"], "entrega": o["entrega"], "urg": urg[p][0], "via": urg[p][1], "nivel": dm.nivel[p],
            "fecha_nec": (tl.HOY + datetime.timedelta(days=urg[p][0])).isoformat() if urg[p][0] is not None else None,
            "almacenes": o["almacenes"], "pedidos_cliente": dm.PEDS.get(o["art"].upper(), []),
            "estado": mt.estado[p], "motivos": mt.motivos[p], "bloqueos": mt.bloqueos.get(p, []), "deps": sorted(dm.dep[p]),
            "sirve": sorted(dm.sirve[p]), "relleno": dm.relleno[p], "ultimo": p in dm.ULTIMO, "bajo_pedido": dm.bajo_pedido(o),
            "de_stock": dm.de_stock[p], "sin_cubrir": dm.sin_cubrir[p], "saltados": o["saltados"],
            "ruta": [{"pos": r["pos"], "op": r["op"], "rec": r["recurso"], "h": r["h"], "estado_seq": r["estado_seq"]} for r in o["ruta"]],
            "h_propias": sum(r["h"] for r in o["propias"]), "h_sct": sum(r["h"] for r in o["sct"]),
            "fin": res["fin_o"].get(p), "nueva": p in nuevas})
    for t in T:
        v = plan[t["id"]]
        salida["tareas"].append({"id": t["id"], "pedido": t["pedido"], "k": t["k"], "rank": t["rank"],
                                 "ops": [{"pos": r["pos"], "op": r["op"], "rec": r["recurso"], "h": r["h"]} for r in t["ops"]],
                                 "h_teo": t["h_teo"], "h": t["h"], "maqs": t["maqs"], "p": v["p"],
                                 "segs": [list(x) for x in v["segs"]], "ini": v["ini"], "fin": v["fin"]})
    salida["carga"] = [[round(res["carga"][(q, d)], 4) for d in range(res["span"])] for q in range(NP)]
    return salida


def resumen(pb: Problema, sol: Solucion, plan: dict) -> str:
    tl, T, res = pb.tl, pb.T, sol.res
    CAPS, PERSONAS, MEJOR = tl.CAPS, tl.PERSONAS, sol.parametros
    cnt = collections.Counter(pb.mt.estado.values())
    h_plan = sum(t["h"] for t in T)
    lineas = [
        f"ESCENARIO {plan['escenario'].upper()} · comprobaciones duras: todo correcto · cuello de botella: {pb.CUELLO}",
        f"órdenes: {dict(cnt)} · tareas en el plan: {pb.N} · {sum(t['h_teo'] for t in T):.2f} h teóricas = {h_plan:.2f} h de reloj",
        f"lo necesario acaba el día {res['span_nec']} · con relleno, {res['span']} días · {res['llenos']} días seguidos con todos al 100 % · "
        f"sin tarea {sum(CAPS) * res['span'] - h_plan:.2f} h de {sum(CAPS) * res['span']:.0f}",
        f"HUECOS antes del último día: {res['huecos']:.2f} h (la regla que manda: 0) · órdenes necesarias tarde: {res['tarde']} · "
        f"búsqueda: {sol.intentos} repartos en {sol.procesos} procesos (semilla {sol.semilla}; reparto: propias {MEJOR[6]}, "
        f"mira {MEJOR[7]}, llena {MEJOR[8]})",
    ]
    for q in range(tl.NP):
        hs = [res["carga"][(q, d)] for d in range(res["span"])]
        hq = sum(max(0.0, CAPS[q] - h) for h in hs[:-1])
        lineas.append(f"  {PERSONAS[q][0]:<7} {CAPS[q]:.1f} h · {sum(hs):>6.2f} h · huecos {hq:5.2f} h · " + " ".join(f"{h:.1f}" for h in hs))
    if pb.dm.avisos:
        lineas += ["avisos:"] + [f"  {a}" for a in pb.dm.avisos]
    return "\n".join(lineas)
