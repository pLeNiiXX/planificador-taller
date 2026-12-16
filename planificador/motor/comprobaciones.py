# -*- coding: utf-8 -*-
"""Fase 6 del motor: comprobaciones duras del plan elegido. Si algo falla, no se entrega ningún plan.

Son independientes del reparto: repasan el resultado contra las reglas (horas, días seguidos, horario de cada
persona, quién puede hacer qué, orden de los pasos, dependencias, sentadas, arranques, solapes y capacidad).
"""
from __future__ import annotations

from ..errores import ErrorPlan
from .problema import Problema
from .taller import EPS


def comprueba(pb: Problema, res: dict) -> list:
    """Lista de incumplimientos (vacía si todo está bien)."""
    tl, T, ORD, estado = pb.tl, pb.T, pb.ORD, pb.mt.estado
    DIA, TRAMOS, PERSONAS, CAPS, NP = tl.DIA, tl.TRAMOS, tl.PERSONAS, tl.CAPS, tl.NP
    MAX_DIAS, MIN_SENTADA, MIN_ARRANQUE = tl.MAX_DIAS, tl.MIN_SENTADA, tl.MIN_ARRANQUE
    plan = res["plan"]; err = []
    for t in T:
        v = plan[t["id"]]
        if abs(sum(x[3] for x in v["segs"]) - t["h"]) > 1e-4: err.append(f'{t["pedido"]}: horas')
        ds = sorted({x[0] for x in v["segs"]})
        if ds != list(range(ds[0], ds[-1] + 1)): err.append(f'{t["pedido"]}: días no seguidos')
        if len(ds) > MAX_DIAS: err.append(f'{t["pedido"]}: {len(ds)} días')
        for d, a, b, h in v["segs"]:
            if not any(d * DIA + x - 1e-6 <= a and b <= d * DIA + y + 1e-6 for x, y in TRAMOS[v["p"]]):
                err.append(f'{t["pedido"]}: fuera del horario de {PERSONAS[v["p"]][0]}')
        if not pb.puede(v["p"], t): err.append(f'{t["pedido"]}: {"/".join(t["maqs"])} con {PERSONAS[v["p"]][0]}')
        if t["prev"] is not None and v["ini"] < plan[t["prev"]]["fin"] - 1e-6: err.append(f'{t["pedido"]}: se adelanta a su paso anterior')
        for q in t["deps"]:
            if v["ini"] < res["fin_o"][q] - 1e-6: err.append(f'{t["pedido"]}: empieza antes de que acabe la {q}')
        if t["h"] <= MIN_SENTADA + EPS and len(v["segs"]) > 1: err.append(f'{t["pedido"]} k{t["k"]}: tarea corta partida')
        if tl.queda_dia(v["p"], v["ini"]) < min(t["h"], MIN_ARRANQUE) - 1e-6:
            err.append(f'{t["pedido"]} k{t["k"]}: arranca sin {MIN_ARRANQUE} h por delante')
        for d, a, b, h in v["segs"]:
            if abs((b - a) - h) > 1e-4: err.append(f'{t["pedido"]} k{t["k"]}: tramo mal medido')
    faltan = [p for p in ORD if estado[p] == "plan" and p not in res["fin_o"]]
    if faltan: err.append(f"órdenes del taller sin planificar: {faltan}")
    for q in range(NP):
        tramos = sorted((a, b) for v in plan.values() if v["p"] == q for _, a, b, _ in v["segs"])
        for (a1, b1), (a2, b2) in zip(tramos, tramos[1:]):
            if a2 < b1 - 1e-6: err.append(f"{PERSONAS[q][0]}: dos tareas a la vez")
        for d in range(res["span"]):
            if res["carga"][(q, d)] > CAPS[q] + 1e-6: err.append(f"{PERSONAS[q][0]} día {d+1}: más horas que su jornada")
    for mq, iv in res["ocup"].items():
        iv = sorted(iv)
        for (a1, b1), (a2, b2) in zip(iv, iv[1:]):
            if a2 < b1 - 1e-6: err.append(f"{mq}: dos órdenes a la vez")
    return err


def exige(pb: Problema, res: dict):
    err = comprueba(pb, res)
    if err:
        raise ErrorPlan("comprobaciones fallidas: " + "; ".join(err[:10]) + (f" (y {len(err) - 10} más)" if len(err) > 10 else ""))
