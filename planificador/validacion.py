# -*- coding: utf-8 -*-
"""Revisión independiente de un plan: vuelve a comprobar las reglas duras y mide las jornadas.

No importa nada del motor: lee solo el plan (el dict de salida/plan.json). Si el motor tuviera un fallo, aquí se ve.

REGLA QUE MANDA: todo el mundo hace su jornada de fabricación entera, todos los días. Un plan con horas sin tarea
antes del último día («huecos») no se entrega sin decirlo. El último día puede quedar a medias: el trabajo se acaba.

Reglas duras que comprueba:
  - cada tarea entera, en días seguidos, sin pasar de max_dias días, dentro del horario de su persona
  - nadie hace dos cosas a la vez ni pasa de su jornada; una máquina, una orden a la vez (de principio a fin)
  - una máquina con operarios solo la llevan ellos; las tareas fijas, su persona
  - pasos de una orden seguidos; un semielaborado acaba antes de que empiece la orden que lo usa
  - tareas cortas (<= min_sentada) de una sentada; nadie arranca con menos de min_arranque h por delante
  - bajo pedido sin pedido de cliente va lo último: en su máquina no entra ninguna orden después
Métricas: días, huecos por persona y día, horas sin tarea el último día, órdenes necesarias tarde.
"""
from __future__ import annotations

import collections
import datetime
import math
from dataclasses import dataclass

EPS = 1e-6


@dataclass
class Validacion:
    res: dict                 # resumen serializable (reglas_ok, errores, días, huecos…)
    carga: list               # horas por persona y día
    libre: list               # horas sin tarea por persona y día
    nombres: list
    caps: list
    dias: list

    @property
    def ok(self) -> bool:
        return self.res["reglas_ok"]


def valida(P: dict, origen: str = "plan") -> Validacion:
    """Revisa un plan (el dict de salida/plan.json) sin usar nada del motor."""
    par = P["parametros"]
    DIA = par.get("dia", 8.0)
    nombres = [n for n, _ in par["personas"]]
    caps = [c for _, c in par["personas"]]
    tramos = [par.get("tramos", {}).get(n, [[0.0, c]]) for n, c in par["personas"]]
    max_dias = par["max_dias"]; min_sentada = par.get("min_sentada", 1.5); min_arranque = par.get("min_arranque", 1.0)
    operarios = {m: {nombres.index(x) for x in qs} for m, qs in par.get("operarios", {}).items()}
    turno = par.get("turno_maquina")
    dias = P["dias"]; span = P["span"]
    T = P["tareas"]; O = {o["pedido"]: o for o in P["ordenes"]}
    err = []

    por_orden = collections.defaultdict(list)
    for t in T: por_orden[t["pedido"]].append(t)
    for ts in por_orden.values(): ts.sort(key=lambda t: t["k"])
    fin_orden = {p: max(t["fin"] for t in ts) for p, ts in por_orden.items()}

    def queda_dia(q, s):
        d = int(s // DIA + 1e-9); off = s - d * DIA
        return sum(max(0.0, b - max(a, off)) for a, b in tramos[q])

    for t in T:
        q = t["p"]; segs = t["segs"]
        if abs(sum(x[3] for x in segs) - t["h"]) > 1e-4: err.append(f'{t["pedido"]} k{t["k"]}: no suman sus horas')
        ds = sorted({x[0] for x in segs})
        if ds != list(range(ds[0], ds[-1] + 1)): err.append(f'{t["pedido"]} k{t["k"]}: días no seguidos')
        if len(ds) > max_dias: err.append(f'{t["pedido"]} k{t["k"]}: {len(ds)} días (máx {max_dias})')
        for d, a, b, h in segs:
            if abs((b - a) - h) > 1e-4: err.append(f'{t["pedido"]} k{t["k"]}: tramo mal medido')
            if not any(d * DIA + x - EPS <= a and b <= d * DIA + y + EPS for x, y in tramos[q]):
                err.append(f'{t["pedido"]} k{t["k"]}: fuera del horario de {nombres[q]}')
        if t["h"] <= min_sentada + EPS and len(segs) > 1: err.append(f'{t["pedido"]} k{t["k"]}: tarea corta partida')
        if queda_dia(q, t["ini"]) < min(t["h"], min_arranque) - EPS: err.append(f'{t["pedido"]} k{t["k"]}: arranca sin {min_arranque} h por delante')
        for m in t["maqs"]:
            if m in operarios and q not in operarios[m]: err.append(f'{t["pedido"]}: {m} con {nombres[q]}')
    for ped, k, n in par.get("fijas", []):          # tareas con persona fija (según config/taller.json)
        t = next((x for x in T if x["pedido"] == ped and x["k"] == k), None)
        if t and nombres[t["p"]] != n: err.append(f"{ped} k{k}: la tiene que hacer {n} y la hace {nombres[t['p']]}")
    # bajo pedido sin pedido de cliente: lo último. En su máquina no entra ninguna otra orden después.
    ultimo = set(par.get("ultimo", []))
    despues_ultimo = []
    for u in sorted(ultimo & set(por_orden)):
        ini_u = min(t["ini"] for t in por_orden[u])
        maqs_u = {m for t in por_orden[u] for m in t["maqs"]}
        for t in T:
            if t["pedido"] in ultimo or t["ini"] <= ini_u + EPS: continue
            despues_ultimo.append((u, t["pedido"], nombres[t["p"]], int(t["ini"] // DIA) + 1))
            if set(t["maqs"]) & maqs_u:
                err.append(f'{t["pedido"]}: entra en {"/".join(sorted(set(t["maqs"]) & maqs_u))} después de {u}, que va lo último')
    for p, ts in por_orden.items():
        for a, b in zip(ts, ts[1:]):
            if b["ini"] < a["fin"] - EPS: err.append(f'{p}: el paso {b["k"]} empieza antes de que acabe el {a["k"]}')
        for dep in O[p].get("deps", []):
            if dep in fin_orden and ts[0]["ini"] < fin_orden[dep] - EPS:
                err.append(f'{p}: empieza antes de que acabe su semielaborado {dep}')
    faltan = [o["pedido"] for o in P["ordenes"] if o["estado"] == "plan" and o["h_propias"] > 0 and o["pedido"] not in por_orden]
    if faltan: err.append(f"órdenes del taller sin planificar: {faltan}")
    # personas: nada a la vez, sin pasarse de la jornada
    carga = [[0.0] * span for _ in caps]
    for q in range(len(caps)):
        iv = sorted((a, b) for t in T if t["p"] == q for _, a, b, _ in t["segs"])
        for (a1, b1), (a2, b2) in zip(iv, iv[1:]):
            if a2 < b1 - EPS: err.append(f"{nombres[q]}: dos cosas a la vez ({a2:.2f})")
    for t in T:
        for d, a, b, h in t["segs"]: carga[t["p"]][d] += h
    for q in range(len(caps)):
        for d in range(span):
            if carga[q][d] > caps[q] + 1e-4: err.append(f"{nombres[q]} {dias[d]}: {carga[q][d]:.2f} h, más que su jornada")
    # máquinas de un puesto: una orden a la vez, de principio a fin
    maq = collections.defaultdict(list)
    for t in T:
        for m in t["maqs"]: maq[m].append((t["ini"], t["fin"], t["pedido"], t["p"]))
    for m, iv in maq.items():
        iv.sort()
        for x, y in zip(iv, iv[1:]):
            if y[0] < x[1] - EPS: err.append(f"{m}: {x[2]} y {y[2]} a la vez")

    # --- métricas: jornadas completas
    libre = [[max(0.0, caps[q] - carga[q][d]) for d in range(span)] for q in range(len(caps))]
    huecos = {nombres[q]: round(sum(libre[q][:span - 1]), 2) for q in range(len(caps))}
    dias_con_hueco = {nombres[q]: [dias[d] for d in range(span - 1) if libre[q][d] > 0.25] for q in range(len(caps))}
    total = sum(t["h"] for t in T); cap_dia = sum(caps)
    span_min = math.ceil(total / cap_dia - 1e-9)
    # órdenes necesarias que acaban después del día en que hacen falta
    inicio = datetime.date.fromisoformat(dias[0])
    tarde, pasadas = [], []
    for p, f in fin_orden.items():
        o = O[p]
        if o.get("relleno") or not o.get("fecha_nec"): continue
        dfin = datetime.date.fromisoformat(dias[int((f - EPS) // DIA)])
        nec = datetime.date.fromisoformat(o["fecha_nec"])
        if nec < inicio: pasadas.append(p); continue
        if dfin > nec: tarde.append((p, (dfin - nec).days))
    # lo necesario antes que el relleno: cuándo acaba lo necesario
    nec_fin = max((f for p, f in fin_orden.items() if not O[p].get("relleno")), default=0.0)
    alterna = None
    if turno:
        seq = [t["p"] for t in sorted((t for t in T if turno in t["maqs"]), key=lambda t: t["ini"])]
        alterna = {"ordenes": len(seq), "seguidas_misma": sum(1 for a, b in zip(seq, seq[1:]) if a == b),
                   "por_persona": {nombres[q]: seq.count(q) for q in set(seq)}}
    res = {
        "plan": origen, "reglas_ok": not err, "errores": err[:40], "n_errores": len(err),
        "dias": span, "dias_minimo_posible": span_min, "lo_necesario_acaba_dia": int((nec_fin - EPS) // DIA) + 1,
        "huecos_antes_del_ultimo_dia_h": round(sum(huecos.values()), 2), "huecos_por_persona_h": huecos,
        "dias_con_hueco_por_persona": dias_con_hueco,
        "sin_tarea_ultimo_dia_h": round(sum(libre[q][span - 1] for q in range(len(caps))), 2),
        "horas_por_persona": {nombres[q]: round(sum(carga[q]), 2) for q in range(len(caps))},
        "ordenes_necesarias_tarde": tarde, "fecha_ya_pasada_al_empezar": pasadas,
        "maquina_turnos": alterna,
        "ultimo": {u: {"empieza_dia": int(min(t["ini"] for t in por_orden[u]) // DIA) + 1,
                       "acaba_dia": int((fin_orden[u] - EPS) // DIA) + 1,
                       "empiezan_despues": [x[1:] for x in despues_ultimo if x[0] == u]}
                   for u in sorted(ultimo & set(por_orden))},
    }
    return Validacion(res, carga, libre, nombres, caps, dias)


def texto(v: Validacion) -> str:
    res, carga, nombres, caps = v.res, v.carga, v.nombres, v.caps
    out = [f'{"REGLAS: todo correcto" if res["reglas_ok"] else "REGLAS: " + str(res["n_errores"]) + " FALLOS"}']
    out += [f"  ✗ {e}" for e in res["errores"]]
    out.append(f'días: {res["dias"]} (mínimo posible con este trabajo: {res["dias_minimo_posible"]}) · lo necesario acaba el día {res["lo_necesario_acaba_dia"]}')
    out.append(f'HUECOS antes del último día: {res["huecos_antes_del_ultimo_dia_h"]} h · sin tarea el último día: {res["sin_tarea_ultimo_dia_h"]} h')
    for q, n in enumerate(nombres):
        out.append(f'  {n:<7} {caps[q]:.0f} h/día · {sum(carga[q]):6.1f} h · huecos {res["huecos_por_persona_h"][n]:5.1f} h · ' +
                   " ".join(f"{h:.1f}" for h in carga[q]))
    out.append(f'órdenes necesarias tarde: {res["ordenes_necesarias_tarde"] or "ninguna"} · con la fecha ya pasada al empezar: {res["fecha_ya_pasada_al_empezar"]}')
    if res["maquina_turnos"]: out.append(f'turnos de la máquina: {res["maquina_turnos"]}')
    for u, x in res["ultimo"].items():
        out.append(f'lo último (bajo pedido): {u} del día {x["empieza_dia"]} al {x["acaba_dia"]} · después empiezan: ' +
                   (", ".join(f"{p} ({n}, día {d})" for p, n, d in x["empiezan_despues"]) or "nada"))
    return "\n".join(out)
