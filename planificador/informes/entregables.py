# -*- coding: utf-8 -*-
"""Entregables a partir de un plan: la web del planning (una sola pieza, funciona sin conexión) y dos CSV.

    entregables(plan, entrada, cfg) -> Entregables(datos, html, tablas, resumen)

La web es la misma pieza tanto si se abre como archivo (salida/planning.html) como si la sirve el servidor local; en
ese caso se activa la página «Órdenes nuevas», que habla con la API. El aspecto lo da el tema (config: «tema»).
"""
from __future__ import annotations

import collections
import datetime
import json
import pathlib
from dataclasses import dataclass

from ..config import Config
from ..modelos import Entrada

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
SEM = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
n0 = lambda x: f"{x:,.0f}".replace(",", ".")
n2 = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@dataclass
class Entregables:
    datos: dict               # lo que lee la web (DATOS)
    tablas: dict              # nombre de CSV -> filas
    resumen: str


def _construye(PR, STK, CFG):
    EN_RAW = set(STK["stock"])                           # códigos con dato de stock
    DIA = PR["parametros"]["dia"]                        # horas de plan por día laborable
    HI = PR["parametros"].get("hora_inicio", 8.0)        # a qué hora empieza el día del plan
    ALMS = [CFG["almacen_taller"]] + [x["almacen"] for x in CFG.get("subcontratas", [])]

    def fecha(iso):
        d = datetime.date.fromisoformat(iso)
        return {"iso": iso, "d": SEM[d.weekday()], "n": f"{d.day} {MESES[d.month - 1]}", "f": d.strftime("%d/%m/%Y")}

    def maquina(rec, op):
        """Puesto físico que ocupa una operación (igual que en motor/taller.py). None: centro de trabajo o subcontrata."""
        if rec in CFG.get("centros_de_trabajo", []) or rec == CFG.get("recurso_subcontrata", "SCT"): return None
        for palabra, puesto in CFG.get("puestos_por_operacion", {}).get(rec, []):
            if op.lower().startswith(palabra.lower()): return puesto
        return CFG.get("alias_maquinas", {}).get(rec, rec)

    def hora(x, fin=False):
        r = x % DIA
        if fin and r < 1e-9 and x > 1e-9: r = DIA
        m = int(round((HI + r) * 60))
        return f"{m // 60:02d}:{m % 60:02d}"

    # ---------------------------------------------------------------- causas raíz y desbloqueo (escenario prudente)
    ORDP = {o["pedido"]: o for o in PR["ordenes"]}
    # día en que empieza cada orden en el plan: es cuando hace falta tener su material
    INI = {}
    for t in PR["tareas"]:
        if t["pedido"] not in INI or t["ini"] < INI[t["pedido"]]: INI[t["pedido"]] = t["ini"]
    def empieza(p):
        if p not in INI: return None
        return datetime.date.fromisoformat(PR["dias"][int(INI[p] // DIA + 1e-9)]).strftime("%d/%m/%Y")

    def raices(p, visto=()):
        o = ORDP[p]; out = set()
        for b in o["bloqueos"]:
            if b["tipo"] == "dependencia" and b["pedido"] not in visto:
                out |= raices(b["pedido"], visto + (p,))
            elif b["tipo"] in ("insuficiente", "sin_dato", "sin_semi", "espera"):
                out.add((b["tipo"], b["art"]))
            elif b["tipo"] == "subcontratado":
                out.add(("subcontratado", b["art"]))
        return out

    RAIZ = {p: raices(p) for p, o in ORDP.items() if o["bloqueos"]}
    desbloqueo = []
    for causa in sorted({c for cs in RAIZ.values() for c in cs}):
        solo = [p for p, cs in RAIZ.items() if cs == {causa}]
        con_otras = [p for p, cs in RAIZ.items() if causa in cs and cs != {causa}]
        h = sum(ORDP[p]["h_propias"] for p in solo)
        tipo, art = causa
        alm = " · ".join(f"{k} {n0(v)}" for k, v in PR["stock_alm"].get(art, {}).items()) or "0 en todos los almacenes"
        cam = PR["camino"].get(art, 0)
        if tipo == "insuficiente":
            tot = PR["necesidad_total"][art]
            que = f'entre todas las órdenes se piden {n0(tot)}; stock: {alm}' + (f'; en camino {n0(cam)}' if cam else "; nada en camino")
        elif tipo == "espera":
            que = f'stock: {alm}; en camino {n0(cam)} (sin fecha de llegada)'
        elif tipo == "sin_dato":
            que = "no hay dato de stock"
        elif tipo == "sin_semi":
            que = "ninguna orden de la carpeta fabrica lo que falta"
        else:
            que = "llega de una subcontratación sin plazo conocido"
        desbloqueo.append({"tipo": tipo, "art": art, "desc": PR["desc_mat"].get(art, ""), "que": que,
                           "solo": solo, "otras": con_otras, "h": round(h, 2),
                           "h_otras": round(sum(ORDP[p]["h_propias"] for p in con_otras), 2)})
    for d in desbloqueo:
        ps = d["solo"] + d["otras"]
        fechas = [INI[p] for p in ps if p in INI]
        d["primera"] = (datetime.date.fromisoformat(PR["dias"][int(min(fechas) // DIA + 1e-9)]).strftime("%d/%m/%Y") if fechas else None)
        d["primera_iso"] = PR["dias"][int(min(fechas) // DIA + 1e-9)] if fechas else None
        d["stock"] = PR["stock_alm"].get(d["art"], {}) if d["art"] in EN_RAW else None
        d["camino"] = PR["camino"].get(d["art"], 0) if d["art"] in EN_RAW else None
        d["necesidad"] = PR["necesidad_total"].get(d["art"])
    desbloqueo.sort(key=lambda d: (-(d["h"] + d["h_otras"]), d["art"]))

    # ---------------------------------------------------------------- fichas de stock

    por_pedido = collections.defaultdict(list)
    for l in PR["lineas"]: por_pedido[l["pedido"]].append(l)
    afecta = collections.defaultdict(set)          # pedido bloqueado -> órdenes que arrastra
    for p, o in ORDP.items():
        for b in o["bloqueos"]:
            if b["tipo"] == "dependencia": afecta[b["pedido"]].add(p)
    def arrastra(p, visto=()):
        out = []
        for q in sorted(afecta[p]):
            if q in visto: continue
            out.append(q); out += arrastra(q, visto + (p,))
        return out

    fichas = []
    for l in PR["lineas"]:
        if l["clase"] not in ("insuficiente", "sin dato", "crítico", "espera"): continue
        if l["clase"] == "crítico" and not l["reserva"]: continue      # la orden ya está bloqueada por otra cosa
        o = ORDP[l["pedido"]]; a = l["art"]
        total = PR["necesidad_total"][a]; st = PR["stock0"][a]
        fuera = o["h_propias"] == 0
        sujeto = "La orden va a subcontrata" if fuera else "La orden está en el plan"
        antes_de = "antes de mandarla a la subcontrata" if fuera else "antes de que empiece la orden"
        f = {"clase": l["clase"], "pedido": o["pedido"], "rank": o["rank"], "art_orden": o["art"], "desc_orden": o["desc"],
             "cant_orden": o["cant"], "taller": o["h_propias"] > 0, "estado": o["estado"],
             "material": a, "desc": l["desc"], "necesita": l["cant"]}
        arr = arrastra(o["pedido"])
        arr_txt = (" Afecta también a " + ", ".join(f'{q} ({ORDP[q]["art"]})' for q in arr) + ".") if arr else ""
        emp = empieza(o["pedido"])
        f["cuando"] = (f"el {emp}, que es cuando empieza la orden en el plan" if emp else
                       "cuando se mande a la subcontrata" + (f" (hace falta el producto el {datetime.date.fromisoformat(o['fecha_nec']):%d/%m/%Y})" if o["fecha_nec"] else ""))
        alm = " · ".join(f"{k} {n0(v)}" for k, v in PR["stock_alm"].get(a, {}).items()) or "0 en todos los almacenes"
        usa = " + ".join(l["almacenes"])
        if l["clase"] == "espera":
            disp = l["antes"]; falta = l["cant"] - disp
            f.update(stock=f"{alm} (esta orden tira de {usa})" + (f" · quedan {n0(disp)} tras las órdenes que van antes" if disp + 0.5 < sum(PR['stock_alm'].get(a, {}).get(x, 0) for x in l['almacenes']) else ""),
                     restante=f"{n0(disp - l['cant'])}", deficit=f"{n0(falta)} · en camino {n0(l['camino'])}",
                     impacto=f"{sujeto}, pero con lo que hay hoy no se puede completar: depende de que llegue lo que está en camino." + arr_txt,
                     accion=f"Confirmar que las {n0(l['camino'])} uds de {a} que están en camino llegan {antes_de}.")
        elif l["clase"] == "insuficiente":
            disp = l["antes"]; falta = l["cant"] - disp
            f.update(stock=f"{alm} (esta orden tira de {usa})" + (f" · quedan {n0(disp)} tras las órdenes que van antes" if disp + 0.5 < sum(PR['stock_alm'].get(a, {}).get(x, 0) for x in l['almacenes']) else ""),
                     restante=f"{n0(disp - l['cant'])}", deficit=f"{n0(falta)}",
                     impacto=f"{sujeto}, pero con este stock no se puede completar." + (f" En camino solo hay {n0(l['camino'])}." if l["camino"] else " No hay nada en camino.") + arr_txt,
                     accion=(f"Conseguir {n0(falta)} uds de {a} {antes_de}"
                             + (f", o fabricar {n0(disp / l['cant'] * o['cant'])} uds en vez de {n0(o['cant'])} con lo que hay." if disp > 0 else ".")))
        elif l["clase"] == "sin dato":
            f.update(stock="sin dato: el código no tiene stock registrado", restante="—", deficit="desconocido",
                     impacto=f"{sujeto}, pero no se sabe si hay material." + arr_txt,
                     accion=f"Comprobar el código {a} en el ERP: hacen falta {n0(l['cant'])} uds.")
        else:
            otras = sorted({x["pedido"] for x in PR["lineas"] if x["art"] == a and x["pedido"] != o["pedido"]})
            f.update(stock=f"{alm} (esta orden tira de {usa}; disponibles {n0(l['antes'])})", restante=f"{n0(l['despues'])}", deficit="no",
                     impacto=(f"Llega para esta orden, pero entre todas las órdenes de la carpeta se piden {n0(total)} y hay {n0(st)}: "
                              f"el material se acaba y alguna de las otras que lo usan ({', '.join(otras)}) se queda sin él."),
                     accion=f"Reponer {n0(total - st)} uds de {a} si se quieren hacer todas las órdenes que lo usan.")
        fichas.append(f)
    orden_clase = {"insuficiente": 0, "espera": 1, "sin dato": 2, "crítico": 3}
    fichas.sort(key=lambda f: (orden_clase[f["clase"]], not f["taller"], f["material"], f["rank"]))

    # ---------------------------------------------------------------- escenarios para la web
    def escenario(P):
        dias = [fecha(x) for x in P["dias"]]
        ords = {o["pedido"]: o for o in P["ordenes"]}
        tareas = []
        for t in P["tareas"]:
            o = ords[t["pedido"]]
            # dentro de un paquete las operaciones van seguidas: se reparten las horas de cada día en orden
            cola = [dict(x, resto=x["h"] * P["parametros"]["factor"]) for x in t["ops"]]
            seq = []
            for d, a, b, h in t["segs"]:
                q = h; ini = a
                for x in cola:
                    if q <= 1e-7 or x["resto"] <= 1e-7: continue
                    u = min(q, x["resto"])
                    seq.append({"d": d, "op": x["op"], "rec": x["rec"], "maq": maquina(x["rec"], x["op"]), "h": round(u, 2),
                                "ini": hora(ini), "fin": hora(ini + u, True), "a": round(ini - d * DIA, 4), "b": round(ini + u - d * DIA, 4)})
                    x["resto"] -= u; q -= u; ini += u
            tareas.append({"id": t["id"], "pedido": t["pedido"], "rank": t["rank"], "p": t["p"], "art": o["art"],
                           "etq": t["ops"][0]["op"] if len(t["ops"]) == 1 else f'{t["ops"][0]["op"]} + {len(t["ops"]) - 1} más',
                           "ops": [x["op"] for x in t["ops"]], "rec": "+".join(dict.fromkeys(x["rec"] for x in t["ops"])),
                           "maqs": t["maqs"], "h": round(t["h"], 2), "h_teo": round(t["h_teo"], 2),
                           "d0": t["segs"][0][0], "d1": t["segs"][-1][0], "ini": hora(t["ini"]), "fin": hora(t["fin"], True),
                           "relleno": o["relleno"], "ultimo": o.get("ultimo", False), "urg": o["urg"], "seq": seq,
                           "dias": [{"d": d, "h": round(h, 2), "ini": hora(a), "fin": hora(b, True), "a": round(a - d * DIA, 4),
                                     "b": round(b - d * DIA, 4)} for d, a, b, h in t["segs"]]})
        fin_o = {}
        for t in tareas:
            fin_o.setdefault(t["pedido"], [99, -1]); fin_o[t["pedido"]][0] = min(fin_o[t["pedido"]][0], t["d0"])
            fin_o[t["pedido"]][1] = max(fin_o[t["pedido"]][1], t["d1"])
        fin_real = {}
        for t in tareas:
            x = fin_real.get(t["pedido"])
            if x is None or t["d1"] > x: fin_real[t["pedido"]] = t["d1"]
        ordenes = []
        for o in P["ordenes"]:
            fn = datetime.date.fromisoformat(o["fecha_nec"]) if o["fecha_nec"] else None
            ff = datetime.date.fromisoformat(P["dias"][fin_real[o["pedido"]]]) if o["pedido"] in fin_real else None
            o = dict(o, fin_fecha=ff.isoformat() if ff else None,
                     margen=(fn - ff).days if (fn and ff) else None)
            ordenes.append({"pedido": o["pedido"], "ot": o["ot"], "rank": o["rank"], "art": o["art"], "desc": o["desc"],
                            "cant": o["cant"], "cli": o["cli"], "entrega": o["entrega"], "urg": o["urg"], "via": o["via"],
                            "estado": o["estado"], "motivos": o["motivos"], "relleno": o["relleno"], "ultimo": o.get("ultimo", False),
                            "bajo_pedido": o.get("bajo_pedido", False), "nueva": o.get("nueva", False),
                            "h_propias": round(o["h_propias"], 2), "h_sct": round(o["h_sct"], 2),
                            "saltados": o["saltados"], "ruta": o["ruta"], "d0": fin_o.get(o["pedido"], [None, None])[0],
                            "d1": fin_o.get(o["pedido"], [None, None])[1], "sirve": o["sirve"], "deps": o["deps"],
                            "fecha_nec": o["fecha_nec"], "fin_fecha": o["fin_fecha"], "margen": o["margen"],
                            "almacenes": o["almacenes"], "ud": o["ud"], "pedidos_cliente": o["pedidos_cliente"],
                            "raiz": sorted([list(c) for c in RAIZ.get(o["pedido"], set())]),
                            "directos": [{"tipo": b["tipo"], "art": b.get("art"), "pedido": b.get("pedido")} for b in o["bloqueos"]],
                            "lineas": [[l["art"], l["desc"], l["cant"], l["antes"], l["despues"], l["clase"], "+".join(l["almacenes"]),
                                        l["camino"], l["reserva"]]
                                       for l in sorted(por_pedido[o["pedido"]], key=lambda l: (l["clase"] == "suficiente", l["art"]))]})
        # de dónde sale la necesidad: pedido de cliente, reposición de stock (consumo) o relleno
        def cat(o, visto=()):
            if o["relleno"]: return "relleno"
            v = o["via"] or ""
            if v.startswith("pedido de") or v.startswith("fecha de la orden"): return "cliente"
            if v.startswith("hereda de la "):
                q = v.split()[-1]
                if q in ords and q not in visto: return cat(ords[q], visto + (o["pedido"],))
            return "stock"
        for o in ordenes: o["cat"] = cat(ords[o["pedido"]])
        cats = {o["pedido"]: o["cat"] for o in ordenes}
        for t in tareas: t["cat"] = cats[t["pedido"]]
        maq = collections.defaultdict(list)
        for t in tareas:
            for m in t["maqs"]: maq[m].append({"pedido": t["pedido"], "p": t["p"], "d0": t["d0"], "d1": t["d1"],
                                               "ini": t["ini"], "fin": t["fin"], "h": t["h"]})
        for v in maq.values(): v.sort(key=lambda x: (x["d0"], x["ini"]))
        h_plan = sum(t["h"] for t in tareas)
        cap = sum(c for _, c in P["parametros"]["personas"])
        return {"nombre": P["escenario"], "dias": dias, "span": P["span"], "span_nec": P["span_nec"], "cuello": P["cuello"],
                "tareas": tareas, "ordenes": ordenes, "carga": P["carga"], "maquinas": maq,
                "h_plan": round(h_plan, 2), "h_teo": round(sum(t["h_teo"] for t in tareas), 2),
                "sin_tarea": round(cap * P["span"] - h_plan, 2), "capacidad": cap * P["span"],
                "cuenta": dict(collections.Counter(o["estado"] for o in P["ordenes"]))}

    # secuencias: pasos que hace cada orden y los que se salta
    seqs = collections.defaultdict(list)
    for r in STK["secuencias"]:
        seqs[r["Articulo"]].append((int(r["Paso"]), r["Operacion"], r["Estado"]))
    secuencias = []
    for o in sorted(PR["ordenes"], key=lambda o: o["rank"]):
        if len(o["ruta"]) < 2 and not o["saltados"]: continue
        secuencias.append({"pedido": o["pedido"], "art": o["art"], "desc": o["desc"], "rank": o["rank"],
                           "pasos": [{"op": r["op"], "rec": r["rec"], "pos": r["pos"], "h": r["h"]} for r in o["ruta"]],
                           "saltados": o["saltados"],
                           "estado": "confirmada" if all(e == "confirmada" for _, _, e in seqs.get(o["art"], [(0, 0, "pdf")])) else "sin confirmar"})

    DATOS = {"hoy": PR["parametros"]["hoy"], "inicio": PR["parametros"]["inicio"],
             "personas": [{"nombre": n, "cap": c, "tramos": PR["parametros"]["tramos"][n]} for n, c in PR["parametros"]["personas"]],
             "jornada": {"dia": DIA, "inicio": HI, "operarios": PR["parametros"].get("operarios", {}),
                         "excepcion": PR["parametros"].get("excepcion_maquina"), "turno": PR["parametros"].get("turno_maquina"),
                         "fijas": PR["parametros"].get("fijas", [])},
             "max_dias": PR["parametros"]["max_dias"], "factor": PR["parametros"]["factor"],
             "h_taller_total": round(sum(o["h_propias"] for o in PR["ordenes"]), 2),
             "h_sct_total": round(sum(o["h_sct"] for o in PR["ordenes"]), 2),
             "escenarios": {"prudente": escenario(PR)},
             "desbloqueo": desbloqueo, "fichas": fichas, "secuencias": secuencias, "avisos": PR["avisos"],
             "generado": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
             "datos_del": datetime.date.fromisoformat(PR["parametros"]["hoy"]).strftime("%d/%m/%Y"),
             "taller": CFG.get("nombre", ""), "nota": CFG.get("nota", ""),
             "clientes_bajo_pedido": CFG.get("clientes_bajo_pedido", []),
             "cfg": {k: CFG.get(k) for k in ("centros_de_trabajo", "puestos_por_operacion", "subcontratas", "almacen_taller",
                                              "almacen_terminado", "tareas_fijas", "recurso_subcontrata", "cliente_stock",
                                              "jornada", "horas_efectivas")},
             "reglas": {k: PR["parametros"].get(k) for k in ("min_tarea", "min_sentada", "min_arranque", "intentos", "festivos")},
             "fuentes": [["Órdenes de fabricación", "datos/ordenes.csv, con su ruta (rutas.csv) y sus materiales (materiales.csv)"],
                         ["Proyección de stock", "datos/articulos.csv (stock, pedidos de venta y consumo medio por artículo)"],
                         ["Stock por almacén", "datos/stock.csv (" + ", ".join(ALMS) + " y producto terminado)"],
                         ["Pedidos de cliente", "datos/pedidos.csv (unidades pendientes y fecha de entrega)"],
                         ["Orden de los pasos", "datos/secuencias.csv"],
                         ["Órdenes nuevas", "datos/ordenes_nuevas.csv (dadas de alta en el planificador), con la ruta y los materiales del catálogo"]]}

    # ---------------------------------------------------------------- CSV
    tablas = {}
    num = lambda x: "" if x is None else f"{x:.2f}".replace(".", ",")
    filas = [["Escenario", "Persona", "Dia", "Fecha", "Desde", "Hasta", "Prioridad", "Pedido", "OT", "Articulo", "Operacion",
              "Recurso", "Horas de reloj ese dia", "Relleno (no hace falta)", f"Dias hasta que hace falta (desde el {DATOS['datos_del'][:5]})"]]
    for clave, E in DATOS["escenarios"].items():
        ords = {o["pedido"]: o for o in E["ordenes"]}
        for t in sorted(E["tareas"], key=lambda t: (t["p"], t["d0"], t["ini"])):
            o = ords[t["pedido"]]
            for x in t["seq"]:
                filas.append([clave, DATOS["personas"][t["p"]]["nombre"], x["d"] + 1, E["dias"][x["d"]]["f"], x["ini"], x["fin"],
                              t["rank"], t["pedido"], o["ot"], t["art"], x["op"], x["rec"], num(x["h"]),
                              "bajo pedido: lo ultimo" if t["ultimo"] else "si" if t["relleno"] else "", num(o["urg"])])
    tablas["plan_tareas.csv"] = filas
    filas = [["Prioridad", "Pedido", "Articulo de la orden", "Estado de la orden", "Hace falta el", "Material", "Descripcion",
              *[f"Stock {a}" for a in ALMS], "En camino", "Tira de", "Disponible para esta orden", "Necesita", "Queda",
              "Deficit", "Clase", "Necesidad de todas las ordenes", "Reserva stock"]]
    for l in sorted(PR["lineas"], key=lambda l: (ORDP[l["pedido"]]["rank"], l["art"])):
        o = ORDP[l["pedido"]]; sa = PR["stock_alm"].get(l["art"], {})
        fal = (l["cant"] - l["antes"]) if (l["antes"] is not None and l["cant"] > l["antes"]) else None
        fn = datetime.date.fromisoformat(o["fecha_nec"]).strftime("%d/%m/%Y") if o["fecha_nec"] else ""
        raw = l["art"] in EN_RAW
        filas.append([o["rank"], l["pedido"], o["art"], o["estado"], fn, l["art"], l["desc"],
                      *[num(sa.get(a, 0)) if raw else "" for a in ALMS], num(PR["camino"].get(l["art"], 0)) if raw else "", "+".join(l["almacenes"]),
                      num(l["antes"]), num(l["cant"]), num(l["despues"]), num(fal), l["clase"], num(PR["necesidad_total"][l["art"]]),
                      "si" if l["reserva"] else "no"])
    tablas["control_stock.csv"] = filas

    return DATOS, tablas, desbloqueo, fichas


def entregables(plan: dict, entrada: Entrada, cfg: Config) -> Entregables:
    stk = {"stock": entrada.stock, "secuencias": entrada.secuencias_motor()}
    datos, tablas, desbloqueo, fichas = _construye(plan, stk, cfg.crudo)
    datos["tema"] = cfg.tema
    res = (f"desbloqueo: {len(desbloqueo)} causas · fichas: {dict(collections.Counter(f['clase'] for f in fichas))}")
    return Entregables(datos, tablas, res)
