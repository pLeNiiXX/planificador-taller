# -*- coding: utf-8 -*-
"""Fase 3 del motor: convertir las órdenes que entran en el plan en tareas y precalcular todo lo que el reparto
consulta miles de veces (quién puede hacer cada tarea, cadenas, límites de fecha, la «raya» del último día lleno).

Un Problema es inmutable una vez construido: el reparto y la búsqueda solo lo leen. Así se puede compartir entre
procesos sin copiarlo (fork) y el resultado no depende de quién haga cada trozo de búsqueda.
"""
from __future__ import annotations

import collections
import datetime
import math

from ..errores import ErrorPlan
from .demanda import Demanda
from .material import Material
from .taller import EPS, Taller


class Problema:
    def __init__(self, tl: Taller, dm: Demanda, mt: Material):
        self.tl, self.dm, self.mt = tl, dm, mt
        ORD, ORDEN, RANK, relleno, urg, dep, sirve = dm.ORD, dm.ORDEN, dm.RANK, dm.relleno, dm.urg, dm.dep, dm.sirve
        estado = mt.estado
        MIN_TAREA, FACTOR, MAX_DIAS, CAPS, NP = tl.MIN_TAREA, tl.FACTOR, tl.MAX_DIAS, tl.CAPS, tl.NP
        OPERARIOS, DIA = tl.OPERARIOS, tl.DIA

        # ---------------------------------------------------------- tareas (paquetes) de lo que entra en el plan
        def paquetes(ops):
            """Las operaciones de menos de min_tarea se juntan con la de al lado."""
            pk = [[r] for r in ops]
            while len(pk) > 1:
                i = next((i for i, g in enumerate(pk) if sum(r["h"] for r in g) < MIN_TAREA - EPS), None)
                if i is None: break
                j = i + 1 if i + 1 < len(pk) else i - 1
                a, b = min(i, j), max(i, j)
                pk[a] = pk[a] + pk[b]; del pk[b]
            return pk

        T = []
        for p in ORDEN:
            if estado[p] != "plan": continue
            prev = None
            for k, g in enumerate(paquetes(ORD[p]["propias"])):
                h_teo = sum(r["h"] for r in g)
                recs = collections.Counter()
                for r in g: recs[r["recurso"]] += r["h"]
                T.append({"id": len(T), "pedido": p, "k": k, "ops": g, "h_teo": h_teo, "h": h_teo * FACTOR,
                          "maqs": sorted({tl.maquina(r["recurso"], r["op"]) for r in g} - {None}),
                          "recs": {x: y / h_teo for x, y in recs.items()} if h_teo else {},
                          "rank": RANK[p], "prev": prev, "relleno": relleno[p],
                          "deps": sorted(pr for pr in dep[p] if estado.get(pr) == "plan") if k == 0 else []})
                prev = T[-1]["id"]
        if not T:
            raise ErrorPlan("no hay ninguna tarea que hacer en el taller")
        N = len(T)
        por_orden = collections.defaultdict(list)
        for t in T: por_orden[t["pedido"]].append(t["id"])
        # tareas que la jornada más corta no acaba en MAX_DIAS días: solo las puede hacer quien tiene jornada más larga
        solo_larga = lambda t: t["h"] > MAX_DIAS * min(CAPS) + EPS
        NOMBRE = tl.INDICE
        FIJA = {}
        for t in T:
            _f = tl.fija_de(t["ops"])
            if len(_f) > 1:
                raise ErrorPlan(f'{t["pedido"]} paso {t["k"] + 1}: junta tareas fijas de {sorted(_f)} en un mismo paquete')
            if _f: FIJA[t["id"]] = NOMBRE[_f.pop()]
        puede = lambda p, t: all(p in OPERARIOS[m] for m in t["maqs"] if m in OPERARIOS) and FIJA.get(t["id"], p) == p
        # cuello de botella: la máquina de un solo puesto con más horas necesarias
        carga_maq = collections.Counter()
        for t in T:
            if not t["relleno"]:
                for mq in t["maqs"]: carga_maq[mq] += t["h"]
        CUELLO = carga_maq.most_common(1)[0][0] if carga_maq else None
        PESO = {p: 1.0 / RANK[p] for p in ORD}

        # calendario de días laborables del plan y último día en que puede acabar cada orden necesaria
        DIAS_CAL = tl.dias_laborables(tl.HORIZONTE + 2)

        def dia_limite(p):
            """Índice del último día del plan en que puede acabar la orden p sin llegar tarde.
               None si es relleno, si no tiene fecha o si la fecha ya había pasado al empezar."""
            if relleno[p] or urg[p][0] is None: return None
            f = tl.HOY + datetime.timedelta(days=urg[p][0])
            if f < tl.INICIO: return None
            return max(d for d, x in enumerate(DIAS_CAL) if x <= f)
        LIMITE = {p: dia_limite(p) for p in ORD}

        SIG = {t["prev"]: t["id"] for t in T if t["prev"] is not None}      # paso siguiente de la misma orden
        MAQ_OP = [any(m in OPERARIOS for m in t["maqs"]) for t in T]         # máquina que solo llevan sus operarios
        LARGA = [solo_larga(t) for t in T]                                    # solo la puede hacer una jornada larga
        ABRE = [(not LARGA[t["id"]]) and SIG.get(t["id"]) is not None and LARGA[SIG[t["id"]]] for t in T]
        PUEDE = [[puede(p, t) and t["h"] <= MAX_DIAS * CAPS[p] + EPS for t in T] for p in range(NP)]
        sin_nadie = [t for t in T if not any(PUEDE[p][t["id"]] for p in range(NP))]
        if sin_nadie:
            t = sin_nadie[0]
            raise ErrorPlan(f'{t["pedido"]} ({ORD[t["pedido"]]["art"]}): nadie puede hacer «{t["ops"][0]["op"]}» '
                            f'({t["h"]:.1f} h de reloj) con estas reglas (operarios de máquina, tareas fijas, '
                            f'máx. {MAX_DIAS} días seguidos)')
        ES_OP = [CAPS[p] >= max(CAPS) - EPS for p in range(NP)]               # jornada larga: máquina y tareas largas
        DEPENDEN = collections.defaultdict(list)                              # orden -> órdenes que esperan a que acabe
        for t in T:
            for q in t["deps"]: DEPENDEN[q].append(t["pedido"])
        ORDENES_PLAN = [p for p in ORDEN if estado[p] == "plan"]
        CORTAS = [p for p in ORDENES_PLAN if any(not LARGA[i] and not MAQ_OP[i] for i in por_orden[p])]
        H_TOTAL = sum(t["h"] for t in T)

        MAQUINAS = sorted({m for t in T for m in t["maqs"]})
        MAQS_ORDEN = {p: {m for i in ids for m in T[i]["maqs"]} for p, ids in por_orden.items()}
        NO_ULT_MAQ = {m: [t["id"] for t in T if m in t["maqs"] and t["pedido"] not in dm.ULTIMO] for m in MAQUINAS}
        AUT_IDS = [t["id"] for t in T if tl.TURNA and tl.TURNA in t["maqs"]]

        # ---------------------------------------------------------- reparto de lo corto (JORNADA COMPLETA)
        # PROPIA: lo que solo puede hacer una jornada larga (su tarea fija, las largas y la máquina con operario).
        # CADENA: días que faltan, como poco, desde que empieza una tarea hasta que acaba su cadena.
        PROPIA = [bool(MAQ_OP[i] or LARGA[i] or (i in FIJA and ES_OP[FIJA[i]])) for i in range(N)]
        PRIMERA = {p: min(por_orden[p]) for p in por_orden}
        SUCES = collections.defaultdict(list)                  # tarea -> tareas que no pueden empezar hasta que acabe
        for t in T:
            if t["id"] in SIG: SUCES[t["id"]].append(SIG[t["id"]])
            else: SUCES[t["id"]] += [PRIMERA[c] for c in DEPENDEN[t["pedido"]] if c in PRIMERA]
        CADENA = [0.0] * N
        for t in reversed(T):
            i = t["id"]
            CADENA[i] = t["h"] / (max(CAPS) if PROPIA[i] else min(CAPS)) + max((CADENA[j] for j in SUCES[i]), default=0.0)
        for _ in range(len(T)):                                # por si algún consumidor va antes en T
            viejo = list(CADENA)
            for t in T:
                i = t["id"]
                CADENA[i] = t["h"] / (max(CAPS) if PROPIA[i] else min(CAPS)) + max((CADENA[j] for j in SUCES[i]), default=0.0)
            if CADENA == viejo: break
        # «raya»: el plan no puede durar menos de DIAS_MIN días; hasta el penúltimo, todos con la jornada llena
        h_maq = sum(T[i]["h"] for i in range(N) if MAQ_OP[i])
        cap_maq = sum(CAPS[q] for q in range(NP) if any(PUEDE[q][i] for i in range(N) if MAQ_OP[i]))
        DIAS_MIN = max(math.ceil(H_TOTAL / sum(CAPS) - 1e-9), math.ceil(h_maq / cap_maq - 1e-9) if cap_maq else 0)
        FIN_LLENO = [(DIAS_MIN - 2) * DIA + tr[-1][1] for tr in tl.TRAMOS]

        # órdenes cuya fecha ya había pasado al empezar: van las primeras, siempre
        PRIMERO = {p for p in ORD if not relleno[p] and urg[p][0] is not None
                   and tl.HOY + datetime.timedelta(days=urg[p][0]) < tl.INICIO}
        OTRA = {q: [x for x in range(NP) if ES_OP[x] and x != q] for q in range(NP)}
        MIN_H = min(t["h"] for t in T)
        BASE_K = {p: float(RANK[p]) for p in ORD}

        # todo queda como atributo de solo lectura
        self.T, self.N, self.por_orden, self.FIJA, self.CUELLO, self.carga_maq = T, N, por_orden, FIJA, CUELLO, carga_maq
        self.PESO, self.DIAS_CAL, self.LIMITE, self.SIG, self.MAQ_OP, self.LARGA = PESO, DIAS_CAL, LIMITE, SIG, MAQ_OP, LARGA
        self.ABRE, self.PUEDE, self.ES_OP, self.DEPENDEN = ABRE, PUEDE, ES_OP, DEPENDEN
        self.ORDENES_PLAN, self.CORTAS, self.H_TOTAL, self.MAQUINAS = ORDENES_PLAN, CORTAS, H_TOTAL, MAQUINAS
        self.MAQS_ORDEN, self.NO_ULT_MAQ, self.AUT_IDS, self.N_AUT = MAQS_ORDEN, NO_ULT_MAQ, AUT_IDS, len(AUT_IDS)
        self.PROPIA, self.CADENA, self.DIAS_MIN, self.FIN_LLENO = PROPIA, CADENA, DIAS_MIN, FIN_LLENO
        self.PRIMERO, self.OTRA, self.MIN_H, self.BASE_K = PRIMERO, OTRA, MIN_H, BASE_K
        self.ORD, self.RANK, self.ULTIMO = ORD, RANK, dm.ULTIMO
        # parámetros iniciales del reparto: (prioridad, pri_op, cede, relevo, alinea, tandas, propias, mira, llena)
        self.INICIAL = (BASE_K, frozenset(), 0.0, 0.0, 0, None, 1, 0.0, 0)

    def puede(self, p, t) -> bool:
        tl = self.tl
        return all(p in tl.OPERARIOS[m] for m in t["maqs"] if m in tl.OPERARIOS) and self.FIJA.get(t["id"], p) == p
