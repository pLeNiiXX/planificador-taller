# -*- coding: utf-8 -*-
"""Fase 4 del motor: el reparto en tiempo continuo (programa), su medida (mide) y la búsqueda local (busca).

Es el núcleo numérico y se ejecuta decenas de miles de veces por plan, en varios procesos. Por eso trabaja sobre
nombres del módulo y no sobre atributos: fija_contexto() los copia del Problema antes de lanzar los procesos (que
heredan el módulo con fork) y el código del reparto queda igual que el que se validó, con el mismo orden de
operaciones en coma flotante. El resultado no depende del número de procesos.

No se llama directamente: usar motor.busqueda.optimiza() o motor.planifica().
"""
import collections, math, random, time

from .taller import EPS, INF

_CONTEXTO = None
NPROC = 1


def fija_contexto(pb, procesos: int = 1):
    """Copia en el módulo todo lo que el reparto lee del problema y del taller."""
    global _CONTEXTO, NPROC
    tl = pb.tl
    nombres = {
        # taller: reglas y calendario
        "DIA": tl.DIA, "CAPS": tl.CAPS, "NP": tl.NP, "TURNA": tl.TURNA, "OPERARIOS": tl.OPERARIOS,
        "HORIZONTE": tl.HORIZONTE, "MIN_ARRANQUE": tl.MIN_ARRANQUE,
        "desde": tl.desde, "queda": tl.queda, "segmentos": tl.segmentos, "reloj": tl.reloj, "mas_horas": tl.mas_horas,
        # problema: tareas y precálculos
        "T": pb.T, "N": pb.N, "por_orden": pb.por_orden, "PESO": pb.PESO, "DIAS_CAL": pb.DIAS_CAL, "LIMITE": pb.LIMITE,
        "SIG": pb.SIG, "MAQ_OP": pb.MAQ_OP, "LARGA": pb.LARGA, "ABRE": pb.ABRE, "PUEDE": pb.PUEDE, "ES_OP": pb.ES_OP,
        "DEPENDEN": pb.DEPENDEN, "ORDENES_PLAN": pb.ORDENES_PLAN, "CORTAS": pb.CORTAS, "H_TOTAL": pb.H_TOTAL,
        "MAQUINAS": pb.MAQUINAS, "MAQS_ORDEN": pb.MAQS_ORDEN, "NO_ULT_MAQ": pb.NO_ULT_MAQ, "AUT_IDS": pb.AUT_IDS,
        "N_AUT": pb.N_AUT, "PROPIA": pb.PROPIA, "CADENA": pb.CADENA, "FIN_LLENO": pb.FIN_LLENO,
        "PRIMERO": pb.PRIMERO, "OTRA": pb.OTRA, "MIN_H": pb.MIN_H, "BASE_K": pb.BASE_K, "INICIAL": pb.INICIAL,
        "ORD": pb.ORD, "RANK": pb.RANK, "ULTIMO": pb.ULTIMO,
    }
    globals().update(nombres)
    NPROC = max(1, int(procesos))
    _CONTEXTO = pb


# ================================================================ código del reparto (sin cambios)
def mide(plan, fin_o):
    """Métricas del plan, calculadas igual que el comprobador (validacion.py)."""
    carga = collections.defaultdict(float)
    for v in plan.values():
        for d, a, b, h in v["segs"]: carga[(v["p"], d)] += h
    span = max(v["segs"][-1][0] for v in plan.values()) + 1 if plan else 0
    huecos = sum(max(0.0, CAPS[q] - carga[(q, d)]) for q in range(NP) for d in range(span - 1))
    tarde, dias_tarde = 0, 0
    for p, f in fin_o.items():
        lim = LIMITE.get(p)
        if lim is None: continue
        dfin = int((f - 1e-6) // DIA)
        if dfin > lim:
            tarde += 1; dias_tarde += (DIAS_CAL[dfin] - DIAS_CAL[lim]).days
    seguidas, fallo, reales = 0, 0.0, []
    if TURNA:
        maq = sorted((plan[i]["ini"], plan[i]["fin"], plan[i]["p"]) for i in AUT_IDS)
        seguidas = sum(1 for a, b in zip(maq, maq[1:]) if a[2] == b[2])
        for j, x in enumerate(maq):                      # tandas de verdad: órdenes seguidas de la misma persona
            if j and x[2] == maq[j - 1][2]: reales[-1] += 1
            else: reales.append(1)
        # guía para la búsqueda (no entra en la clave del plan): en cada orden seguida de la misma persona, cuánto
        # le faltaba a la otra operaria para quedar libre (cuanto menos, más cerca estuvo el relevo)
        fines = collections.defaultdict(list)
        for v in plan.values(): fines[v["p"]].append(v["fin"])
        for a, b in zip(maq, maq[1:]):
            if a[2] != b[2]: continue
            otras = [f - a[1] for q in fines if q != a[2] and ES_OP[q] for f in fines[q] if f >= a[1] - 1e-9]
            fallo += min(min(otras) if otras else DIA, DIA)
    wfin = sum(PESO[p] * f for p, f in fin_o.items())
    nec = [v["segs"][-1][0] for i, v in plan.items() if not T[i]["relleno"]]
    span_nec = max(nec) + 1 if nec else 0
    llenos = 0
    for d in range(span):
        if all(carga[(q, d)] > CAPS[q] - 0.01 for q in range(NP)): llenos += 1
        else: break
    clave = (tarde, dias_tarde, round(huecos, 3), span, seguidas, round(wfin, 3))
    return {"span": span, "span_nec": span_nec, "llenos": llenos, "wfin": wfin, "carga": carga, "huecos": huecos,
            "tarde": tarde, "seguidas": seguidas, "clave": clave, "fallo": round(fallo, 3),
            "tandas": tuple(reales)}


# órdenes cuya fecha ya había pasado al empezar: van las primeras, siempre.

# ---------------------------------------------------------------- reparto en tiempo continuo
def programa(kord, pri_op=frozenset(), cede=0.0, relevo=0.0, alinea=0, tandas=None, propias=0, mira=0.0, llena=0):
    """Reparto por sucesos: en cada instante, quien queda libre coge la tarea que le toca.
       kord    prioridad de cada orden (menor, antes). Las órdenes con la fecha ya pasada van siempre las primeras y las
               de bajo pedido sin pedido, siempre las últimas: la búsqueda no las puede mover.
       pri_op  órdenes cuyos pasos cortos cogen las jornadas de 8 h antes que sus tareas largas.
       cede    horas que la máquina puede esperar a la otra operaria para turnar (0: nunca). La que deja la máquina
               coge otra tarea en ese momento: nadie se queda parado.
       relevo  (sin tandas) si a la que no está en la máquina le quedan menos de «relevo» horas para que la máquina
               acabe su orden, coge tareas cortas que la dejen libre justo entonces (o hasta «cede» horas después).
       alinea  (sin tandas) 1: la que no está en la máquina elige la tarea larga que acaba más cerca de un fin de
               orden de la máquina; 0: por prioridad.
       tandas  turno planificado de la máquina: cuántas órdenes seguidas lleva cada una antes de pasársela a la otra
               (p. ej. (2, 2, 2, 3, 1, 1)). La que no está en la máquina elige lo que la deja libre justo al final de la
               tanda de la otra; si no llega (más de «cede» horas tarde), la otra sigue con la máquina.
       Turnar es una preferencia: nunca se para a nadie para turnar.
       propias jornadas de 8 h: 0, como antes (pri_op, largas, resto); 1, primero lo PROPIO (su tarea
               fija, las largas, la máquina) y lo corto solo si no tienen nada propio que coger; 2, igual, pero si todo
               lo propio las deja con un rato del día que no sirve (< 1 h) y hay algo corto que no, cogen lo corto.
               Con 1 y 2, pri_op son las órdenes cuya tarea propia va antes que las demás.
       mira    peso de la CADENA (días que quedan de su cadena) frente a la prioridad de la orden: lo que abre cadenas
               largas va antes y al final quedan tareas sueltas (0: solo la prioridad, como antes).
       llena   jornadas de 4 h: 1, entre las tareas que no les dejan un rato inútil, la que acaba justo al final
               de su jornada (o la llena de una sentada) antes que las demás; 0, la más prioritaria."""
    kord = dict(kord)
    for p in PRIMERO: kord[p] = -1e6 + RANK[p]
    for p in ULTIMO: kord[p] = 1e6 + RANK[p]
    # prioridad de cada tarea: la de su orden, adelantada por lo que queda de su cadena (mira = 0: la de la orden)
    kt = [kord[t["pedido"]] - mira * CADENA[t["id"]] if t["pedido"] not in ULTIMO and t["pedido"] not in PRIMERO
          else kord[t["pedido"]] for t in T]
    libre = [desde(q, 0.0) for q in range(NP)]
    maq_fin = {m: 0.0 for m in MAQUINAS}             # máquina -> hasta cuándo está ocupada (de principio a fin)
    ocup = collections.defaultdict(list)
    plan, fin_o = {}, {}
    hechas = collections.Counter()
    lista = {t["id"]: 0.0 for t in T if t["prev"] is None and not t["deps"]}   # tarea liberada -> desde cuándo
    ult_op = None                                    # quién llevó la última orden de la máquina que se turna
    n_tanda, en_tanda = -1, 0                        # tanda actual de la máquina y órdenes hechas en ella
    aut_pend = sorted(AUT_IDS, key=lambda i: (kord[T[i]["pedido"]], i))

    def largo_tanda(n):
        return tandas[n] if tandas is not None and 0 <= n < len(tandas) else 10 ** 6

    def fin_previsto(q, t0, n_ord):
        """Cuándo acabaría q las n_ord órdenes siguientes de la máquina empezando en t0."""
        t = t0
        for i in aut_pend[:max(0, n_ord)]: t = mas_horas(q, t, T[i]["h"])
        return t

    pend = N; vueltas = 0
    while pend:
        vueltas += 1
        if vueltas > 20 * N + 2000: return None
        ss = [desde(q, libre[q]) for q in range(NP)]
        ahora = min(ss)
        if ahora >= HORIZONTE * DIA: return None
        # quienes quedan libres a la vez: primero las de jornada larga; para turnar, la que no llevó la última orden
        disp = sorted((q for q in range(NP) if ss[q] <= ahora + 1e-9), key=lambda q: (-CAPS[q], q == ult_op, q))
        ociosos = []
        for p in disp:
            s = ss[p]
            orden_i = sorted((kt[i], T[i]["k"], i) for i, lt in lista.items()
                             if lt <= s + EPS and PUEDE[p][i])
            cands = []
            for _, _, i in orden_i:
                t = T[i]
                if any(maq_fin[m] > s + EPS for m in t["maqs"]): continue
                segs = segmentos(p, s, t["h"])
                if segs is None: continue
                e = segs[-1][2]
                ql = queda(p, e)
                # rato que queda del día al acabar: si es menos de 1 h (y no es cero), no sirve para arrancar nada
                malo = 1 if 1e-6 < ql < MIN_ARRANQUE - EPS else 0
                cands.append((i, segs, e, malo))
                if not ES_OP[p] and not malo and not llena: break   # jornadas de 4 h: la más prioritaria que encaja
            if not cands:
                ociosos.append(p); continue
            if ULTIMO and any(T[c[0]]["pedido"] in ULTIMO for c in cands):
                # lo último (bajo pedido) no arranca mientras quede por hacer otra orden en alguna de sus máquinas:
                # una vez empezada, ninguna otra orden entra después en esas máquinas
                def espera_maq(i):
                    return T[i]["pedido"] in ULTIMO and any(j not in plan for m in MAQS_ORDEN[T[i]["pedido"]]
                                                            for j in NO_ULT_MAQ[m])
                cands = [c for c in cands if not espera_maq(c[0])]
                if not cands:
                    ociosos.append(p); continue
            elegido = None
            if ES_OP[p] and propias:
                # jornada de 8 h: primero lo PROPIO (máquina, tarea fija, largas); lo corto es de las jornadas de 4 h
                aut = [c for c in cands if MAQ_OP[c[0]]]
                suyas = aut or [c for c in cands if PROPIA[c[0]]]
                cortas = [c for c in cands if not PROPIA[c[0]]]
                if suyas:
                    elegido = min(suyas, key=lambda c: (c[3], 0 if T[c[0]]["pedido"] in pri_op else 1, kt[c[0]],
                                                        T[c[0]]["k"], c[0]))
                    if propias == 2 and elegido[3] and not aut:
                        buenas = [c for c in cortas if not c[3]]
                        if buenas: elegido = min(buenas, key=lambda c: (kt[c[0]], T[c[0]]["k"], c[0]))
                elif cortas:
                    elegido = min(cortas, key=lambda c: (c[3], kt[c[0]], T[c[0]]["k"], c[0]))
            elif ES_OP[p]:
                aut = [c for c in cands if MAQ_OP[c[0]]]
                resto = [c for c in cands if not MAQ_OP[c[0]]]
                objetivo = None          # instante en que conviene quedar libre para coger la máquina
                if aut and tandas is not None and ult_op is not None and TURNA:
                    if p == ult_op:
                        if en_tanda >= largo_tanda(n_tanda):
                            # tanda acabada: si la otra llega dentro de «cede» horas, la máquina la espera
                            o = OTRA[p][0]; so = desde(o, libre[o])
                            if resto and s + EPS < so <= s + cede + EPS:
                                aut = []
                                objetivo = fin_previsto(o, so, largo_tanda(n_tanda + 1))
                    elif en_tanda < largo_tanda(n_tanda) and desde(ult_op, libre[ult_op]) <= s + max(cede, 0.0) + EPS:
                        aut = []                 # a la otra le quedan órdenes de su tanda: que siga ella
                elif aut and cede > 0 and p == ult_op and resto and tandas is None:
                    # sin tandas: si la otra operaria queda libre dentro de «cede» horas, la máquina la espera
                    o = OTRA[p][0]; so = desde(o, libre[o]) if OTRA[p] else INF
                    if s + EPS < so <= s + cede + EPS:
                        aut = []
                if aut:
                    if tandas is not None:
                        elegido = min(aut, key=lambda c: (kord[T[c[0]]["pedido"]], c[0]))
                    else:
                        elegido = min(aut, key=lambda c: (c[3], kord[T[c[0]]["pedido"]], c[0]))
                else:
                    tm = maq_fin.get(TURNA, 0.0) if TURNA else 0.0
                    if (objetivo is None and tandas is not None and TURNA and aut_pend and ult_op is not None
                            and p != ult_op):
                        # soy la que no está en la máquina: conviene quedar libre al acabar la tanda de la otra
                        falta = largo_tanda(n_tanda) - en_tanda
                        objetivo = fin_previsto(ult_op, max(tm, s), falta) if falta > 0 else max(tm, s)
                    if objetivo is not None and objetivo > s + EPS:
                        cabe = [c for c in resto if c[2] <= objetivo + cede + EPS]
                        if cabe:
                            w_obj = reloj(p, objetivo)
                            hs = [(T[c[0]]["h"], c[0]) for c in resto]
                            def fin_coste(e):
                                """Coste de quedar libre en e: esperar a la máquina (si e > objetivo) o hueco sin rellenar."""
                                if e >= objetivo - 1e-6: return 2.0 * (e - objetivo) if e <= objetivo + cede + EPS else None
                                f = w_obj - reloj(p, e)
                                return f if f >= MIN_H - EPS else 5.0 + f
                            def coste(c):
                                pen = fin_coste(c[2])
                                if c[2] < objetivo - 1e-6:
                                    # un paso más con lo que hay ahora, con su horario de verdad (arranque, sentada, días)
                                    s2 = desde(p, c[2])
                                    for h2, i2 in hs:
                                        if i2 == c[0]: continue
                                        sg = segmentos(p, s2, h2)
                                        if sg is None: continue
                                        c2 = fin_coste(sg[-1][2])
                                        if c2 is not None and c2 < pen: pen = c2
                                return (c[3], round(pen, 6), 0 if (LARGA[c[0]] or ABRE[c[0]]) else 1,
                                        kord[T[c[0]]["pedido"]], c[0])
                            elegido = min(cabe, key=coste)
                    otra_en_maq = TURNA and tm > s + EPS and aut_pend
                    if elegido is None and tandas is None and relevo > 0 and otra_en_maq and tm - s < relevo + EPS:
                        # relevo: acabar justo cuando la máquina acaba su orden (o poco después)
                        rel = [c for c in resto if tm - 1e-6 <= c[2] <= tm + max(cede, 1e-6)]
                        if rel:
                            elegido = min(rel, key=lambda c: (c[3], c[2] - tm, kord[T[c[0]]["pedido"]], c[0]))
                        else:
                            cerca = [c for c in resto if c[2] < tm - 0.5 and not c[3] and not LARGA[c[0]]]
                            if cerca:
                                elegido = min(cerca, key=lambda c: (tm - c[2], kord[T[c[0]]["pedido"]], c[0]))
                    if elegido is None:
                        prio = [c for c in resto if T[c[0]]["pedido"] in pri_op and not (LARGA[c[0]] or ABRE[c[0]])]
                        largas = [c for c in resto if LARGA[c[0]] or ABRE[c[0]]]
                        if prio:
                            elegido = min(prio, key=lambda c: (c[3], kord[T[c[0]]["pedido"]], c[0]))
                        elif largas and alinea and otra_en_maq and tandas is None:
                            # fines de orden previstos de la máquina (si la otra sigue con ella, en el orden de prioridad)
                            otra = OTRA[p][0]
                            bs, b = [tm], tm
                            for i in aut_pend[:6]:
                                b = mas_horas(otra, b, T[i]["h"]); bs.append(b)
                            def coste_al(c):
                                w = reloj(p, c[2]); mejor_c = INF
                                for b in bs:
                                    dif = reloj(otra, b) - w            # >0: llega antes y rellena; <0: la máquina espera
                                    if dif >= -1e-6: mejor_c = min(mejor_c, dif if dif <= max(relevo, 1e-6) else 50 + dif)
                                    elif -dif <= cede + 1e-6: mejor_c = min(mejor_c, 2 * (-dif))
                                return (mejor_c, kord[T[c[0]]["pedido"]], c[0])
                            elegido = min(largas, key=coste_al)
                        elif largas:
                            elegido = min(largas, key=lambda c: (c[3], kord[T[c[0]]["pedido"]], T[c[0]]["k"], c[0]))
                        elif resto:
                            elegido = min(resto, key=lambda c: (c[3], kord[T[c[0]]["pedido"]], T[c[0]]["k"], c[0]))
            elif llena:
                # jornadas de 4 h al final: lo que les cabe antes de la raya (último día lleno) antes de lo que la pasa
                raya = FIN_LLENO[p]
                cruza = lambda c: 1 if c[2] > raya + EPS and s < raya - EPS else 0
                if llena == 2 and any(cruza(c) for c in cands):
                    elegido = min(cands, key=lambda c: (c[3], cruza(c), -c[2], kt[c[0]], T[c[0]]["k"], c[0]))
                else:
                    elegido = min(cands, key=lambda c: (c[3], cruza(c), kt[c[0]], T[c[0]]["k"], c[0]))
            else:
                elegido = min(cands, key=lambda c: (c[3], kt[c[0]], T[c[0]]["k"], c[0]))
            if elegido is None:
                ociosos.append(p); continue
            i, segs, e, _ = elegido; t = T[i]
            libre[p] = e
            for m in t["maqs"]:
                maq_fin[m] = e; ocup[m].append((segs[0][1], e))
            if TURNA and TURNA in t["maqs"]:
                if ult_op is None or p != ult_op: n_tanda += 1; en_tanda = 1
                else: en_tanda += 1
                ult_op = p; aut_pend.remove(i)
            plan[i] = {"p": p, "segs": segs, "ini": segs[0][1], "fin": e}
            del lista[i]; pend -= 1
            o = t["pedido"]; hechas[o] += 1
            if i in SIG: lista[SIG[i]] = e
            if hechas[o] == len(por_orden[o]):
                fin_o[o] = e
                for c in DEPENDEN[o]:
                    k0 = por_orden[c][0]
                    if all(q in fin_o for q in T[k0]["deps"]):
                        lista[k0] = max(fin_o[q] for q in T[k0]["deps"])
        if ociosos:
            # nadie puede darles nada ahora: esperan al siguiente suceso (una tarea que se libera, una máquina que
            # queda libre, alguien que acaba) o al final de su jornada. Es un hueco: la clave lo castiga.
            ss2 = [desde(q, libre[q]) for q in range(NP)]
            fut = [x for x in lista.values() if x > ahora + EPS] + [x for x in maq_fin.values() if x > ahora + EPS] + \
                  [x for x in ss2 if x > ahora + EPS]
            nxt = min(fut) if fut else INF
            for p in ociosos:
                fin_j = ahora + queda(p, ahora)
                libre[p] = nxt if nxt < fin_j - EPS else fin_j + EPS
    res = mide(plan, fin_o)
    res.update({"plan": plan, "fin_o": fin_o, "ocup": ocup})
    return res


# ---------------------------------------------------------------- turno de la máquina: estructuras posibles (cuenta rápida)
def perms_multiconjunto(items, tope):
    """Ordenaciones distintas de una lista con repetidos (como mucho «tope»)."""
    cnt = collections.Counter(items); vals = sorted(cnt); out, cur = [], []
    def rec():
        if len(out) >= tope: return
        if len(cur) == len(items): out.append(tuple(cur)); return
        for v in vals:
            if cnt[v]:
                cnt[v] -= 1; cur.append(v); rec(); cur.pop(); cnt[v] += 1
    rec()
    return out

def estructuras_turno(max_seg=10.0, max_sol=60):
    """Posibles turnos de la máquina entre sus dos operarias, con el trabajo corto como si fuera «fluido».
       Mientras una lleva una tanda de órdenes, la otra hace lo que no es máquina: sus tareas largas (que la jornada
       de 4 h no puede hacer) y algo de corto. Para relevar sin huecos, lo que hace la otra tiene que durar lo mismo
       que la tanda (más la espera de la máquina, que no puede pasar de lo que cabe el último día). Devuelve las
       estructuras con más tandas (menos órdenes seguidas de la misma), para sembrar la búsqueda. Solo es una guía:
       el plan de verdad lo hace programa() y lo juzga la clave."""
    import itertools, math, time
    t0 = time.process_time()
    if not TURNA or TURNA not in OPERARIOS: return []
    ops = sorted(OPERARIOS[TURNA])
    if len(ops) != 2 or CAPS[ops[0]] != CAPS[ops[1]] or not AUT_IDS: return []
    cap_op, cap_tot = CAPS[ops[0]], sum(CAPS)
    D = math.ceil(H_TOTAL / cap_tot - 1e-9)
    h_aut = sum(T[i]["h"] for i in AUT_IDS)
    while h_aut > D * cap_op + EPS: D += 1
    ult_total = H_TOTAL - (D - 1) * cap_tot
    aut_ult_min = h_aut - (D - 1) * cap_op
    idle_max = min(cap_op, ult_total) - aut_ult_min                   # lo que la máquina puede esperar en total
    largas = [i for i in range(N) if LARGA[i] and all(PUEDE[q][i] for q in ops)]
    prev_h = {i: (T[T[i]["prev"]]["h"] if T[i]["prev"] is not None and ABRE[T[i]["prev"]] else 0.0) for i in largas}
    h_cortas = H_TOTAL - h_aut - sum(T[i]["h"] for i in largas)
    s_max = h_cortas - (D - 1) * sum(CAPS[q] for q in range(NP) if q not in ops)   # corto que pueden coger ellas
    if idle_max < -EPS or s_max < -EPS: return []
    L_h = [T[i]["h"] for i in largas]
    # secuencias de la máquina: primero las órdenes con fecha pasada; el resto, las duraciones distintas en cualquier orden
    prim = sorted((i for i in AUT_IDS if T[i]["pedido"] in PRIMERO), key=lambda i: RANK[T[i]["pedido"]])
    resto = [round(T[i]["h"], 6) for i in AUT_IDS if i not in prim]
    seqs = perms_multiconjunto(resto, 400)
    cabeza = [round(T[i]["h"], 6) for i in prim]
    # piezas que puede hacer la que está fuera de máquina: cada larga, sola o con su paso corto previo
    piezas = [[(L_h[l], 0)] + ([(L_h[l] + prev_h[largas[l]], 1)] if prev_h[largas[l]] > EPS else []) for l in range(len(largas))]
    n = N_AUT; nl = len(largas); sols = []; mejor = [0]; nodos = [0]

    def subconjuntos(libres):
        """Qué largas (y con o sin su paso previo) van en un mismo rato fuera de máquina."""
        out = [((), 0.0, ())]
        for l in libres:
            out += [(a + (l,), h + ph, pv + (p,)) for a, h, pv in out for ph, p in piezas[l]]
        return out

    def rec(seq, pos, x_prev, usadas, cortas, espera, tandas, asig, esperas):
        nodos[0] += 1
        if nodos[0] > 400000 or time.process_time() - t0 > max_seg: return
        m_ahora = len(tandas)
        if m_ahora + (n - pos) < mejor[0] - 1: return          # ya no llega a las mejores
        libres = [l for l in range(nl) if l not in usadas]
        for b in range(pos + 1, n + 1):
            R = sum(seq[pos:b])
            ultima = b == n
            for sub, Lsub, pv in subconjuntos(libres):
                if ultima:
                    if len(sub) != len(libres): continue
                    aut_ult = aut_ult_min + espera
                    if aut_ult > min(cap_op, ult_total) + EPS: continue
                    ult = x_prev + R - aut_ult
                    if max(0.0, Lsub - ult) > min(cap_op, ult_total - aut_ult) + EPS: continue
                    c = cortas + max(0.0, ult - Lsub)
                    if c > s_max + EPS: continue
                    m = m_ahora + 1
                    mejor[0] = max(mejor[0], m)
                    t_asig = asig + tuple((l, m - 1, p) for l, p in zip(sub, pv))
                    sols.append((m, round(c + 2 * espera, 3), tuple(tandas) + (b - pos,), tuple(seq), t_asig,
                                 tuple(esperas)))
                else:
                    x = max(0.0, Lsub - R - x_prev)
                    if espera + x > idle_max + EPS: continue
                    c = cortas + x_prev + R + x - Lsub + sum(prev_h[largas[l]] for l, p in zip(sub, pv) if p)
                    if c > s_max + EPS: continue
                    rec(seq, b, x, usadas | set(sub), c, espera + x, tandas + (b - pos,),
                        asig + tuple((l, len(tandas), p) for l, p in zip(sub, pv)), esperas + (round(x, 3),))

    for sq in seqs:
        rec(cabeza + list(sq), 0, 0.0, frozenset(), 0.0, 0.0, (), (), ())
    if not sols: return []
    mm = max(s[0] for s in sols)
    sols = sorted({s for s in sols if s[0] >= mm - 1}, key=lambda s: (-s[0], s[1]))[:max_sol]
    return [dict(zip(("n", "coste", "tandas", "seq", "asig", "esperas"), s)) | {"largas": largas} for s in sols]

def semilla_de(est):
    """Parámetros de programa() que siguen una estructura de turno: prioridad de las órdenes de la máquina en el
       orden de la secuencia, tandas, espera máxima de la máquina, y los pasos previos de las largas pronto."""
    k = dict(BASE_K)
    libres = sorted(AUT_IDS, key=lambda i: (T[i]["pedido"] not in PRIMERO, RANK[T[i]["pedido"]]))
    orden = []
    for h in est["seq"]:
        i = next(i for i in libres if abs(T[i]["h"] - h) < 1e-4)
        libres.remove(i); orden.append(i)
    valores = sorted(k[T[i]["pedido"]] for i in orden)
    for i, v in zip(orden, valores): k[T[i]["pedido"]] = v
    tandas = est["tandas"]; m = len(tandas)
    for l, j, p in est["asig"]:
        i = est["largas"][l]
        if T[i]["prev"] is not None and ABRE[T[i]["prev"]] and j < m - 1:
            k[T[i]["pedido"]] = min(k[T[i]["pedido"]], 1.5 + j)      # su paso corto previo, a tiempo
    cede = round(max(est["esperas"], default=0.0) + 0.3, 2)
    return (k, frozenset(), cede, 0.0, 0, tandas) + INICIAL[6:]

# ---------------------------------------------------------------- búsqueda: multiarranque + búsqueda local, en paralelo
PROPIAS = [1, 1, 1, 2, 2, 0]                       # valores que prueba la búsqueda (0: el reparto de antes)
MIRAS = [0.0, 0.0, 0.25, 0.5, 1.0, 2.0, 4.0]
LLENAS = [0, 0, 1, 2]

def tandas_al_azar(rnd):
    """Un turno de máquina al azar: tandas de 1 a 3 órdenes (a veces 4) que suman todas las órdenes de la máquina."""
    if not TURNA: return None                       # sin turno de máquina no hay tandas
    out, quedan = [], N_AUT
    while quedan > 0:
        x = min(quedan, rnd.choice([1, 2, 2, 2, 3, 3, 4]))
        out.append(x); quedan -= x
    return tuple(out)

def mueve_tandas(td, rnd):
    """Cambio pequeño en el turno: partir una tanda, juntar dos, pasar una orden a la vecina, o quitar/poner tandas."""
    if not TURNA: return None                       # sin turno de máquina no hay tandas
    if td is None or rnd.random() < 0.05:
        return tandas_al_azar(rnd) if td is None or rnd.random() < 0.5 else None
    td = list(td); mv = rnd.random()
    j = rnd.randrange(len(td))
    if mv < 0.3 and td[j] >= 2:
        a = rnd.randint(1, td[j] - 1); td[j:j + 1] = [a, td[j] - a]
    elif mv < 0.6 and len(td) >= 2:
        j = min(j, len(td) - 2); td[j:j + 2] = [td[j] + td[j + 1]]
    elif len(td) >= 2:
        k = j + 1 if j + 1 < len(td) and (j == 0 or rnd.random() < 0.5) else j - 1
        if td[j] >= 2: td[j] -= 1; td[k] += 1
    return tuple(td)

def busca(semilla, iters, inicio=None, tope=None):
    """Búsqueda local sobre la prioridad de las órdenes y los parámetros del reparto. Acepta el cambio si la guía
       no empeora y guarda el mejor plan por la clave completa; si se estanca, vuelve al mejor o arranca de nuevo.
       Guía normal: la clave sin el fin ponderado, más lo cerca que quedaron los relevos de la máquina.
       Con «tope» (búsqueda sembrada con un turno): primero no pasar de «tope» órdenes seguidas de la misma persona,
       y con eso quitar huecos; así la búsqueda arregla los huecos sin deshacer el turno. La clave de verdad (huecos
       antes que turno) es la que elige el plan al final."""
    rnd = random.Random(semilla)
    def llave(r):
        if r is None: return (INF,)
        c = r["clave"]
        if tope is None: return c[:5] + (r["fallo"],)
        return (c[0], c[1], max(0, c[4] - tope), c[2], c[3], c[4], r["fallo"])
    def arranque():
        if inicio is not None and tope is not None:
            # sembrada: se vuelve a la semilla con un poco de ruido en las prioridades
            k = {p: v + rnd.gauss(0.0, rnd.choice([0.0, 1.0, 3.0])) for p, v in inicio[0].items()}
            return (k,) + tuple(inicio[1:])
        sig = rnd.choice([0.0, 1.0, 3.0, 6.0, 12.0])
        k = {p: BASE_K[p] + rnd.gauss(0.0, sig) for p in ORD}
        dens = rnd.choice([0.0, 0.0, 0.05, 0.15])
        po = frozenset(p for p in CORTAS if rnd.random() < dens)
        return (k, po, rnd.choice([0.0, 0.0, 0.1, 0.25, 0.5, 1.0, 1.5, 2.0]), rnd.choice([0.0, 0.0, 1.0, 2.0, 3.0, 5.0]),
                rnd.choice([0, 1]), tandas_al_azar(rnd) if rnd.random() < 0.6 else None,
                rnd.choice(PROPIAS), rnd.choice(MIRAS), rnd.choice(LLENAS))
    cur = inicio if inicio is not None else (INICIAL if semilla % 3 == 0 else arranque())
    r = programa(*cur)
    cur_g = llave(r)
    cur_t = r["tandas"] if r else None                  # tandas que salieron de verdad en el plan actual
    best, best_c = cur, (r["clave"] if r else (INF,))
    best_g, best_gp = cur_g, cur                        # lo mejor según la guía de este trozo (con su tope)
    sin_mejora = 0
    for it in range(iters):
        k, po, cd, rl, al, td = dict(cur[0]), set(cur[1]), cur[2], cur[3], cur[4], cur[5]
        pr, mi, ll = cur[6], cur[7], cur[8]
        mv = rnd.random()
        if mv < 0.4:
            for _ in range(rnd.choice([1, 1, 2, 3])):
                p = rnd.choice(ORDENES_PLAN); k[p] += rnd.gauss(0.0, rnd.choice([1.0, 3.0, 8.0, 20.0]))
        elif mv < 0.72:
            a, b = rnd.sample(ORDENES_PLAN, 2); k[a], k[b] = k[b], k[a]
        elif mv < 0.8:
            a, b = rnd.sample([T[i]["pedido"] for i in AUT_IDS], 2) if len(AUT_IDS) > 1 else (None, None)
            if a: k[a], k[b] = k[b], k[a]
        elif mv < 0.85:
            p = rnd.choice(CORTAS); po ^= {p}
        elif not TURNA:
            # sin turno de máquina, cede, relevo, alinea y tandas no hacen nada: se mueven los parámetros del reparto
            # de lo corto, o dos órdenes vecinas en prioridad
            if mv < 0.89: pr = rnd.choice(PROPIAS)
            elif mv < 0.93: mi = rnd.choice(MIRAS)
            elif mv < 0.95: ll = rnd.choice(LLENAS)
            else:
                ps = sorted(ORDENES_PLAN, key=lambda p: (k[p], p))
                j = rnd.randrange(len(ps) - 1); a, b = ps[j], ps[j + 1]
                k[a], k[b] = k[b], k[a]
        elif mv < 0.9:
            cd = rnd.choice([0.0, 0.05, 0.1, 0.25, 0.5, 1.0, 1.5, 1.75, 2.0, 2.5, 3.0])
        elif mv < 0.93:
            rl = rnd.choice([0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0])
        elif mv < 0.94:
            al = 1 - al
        else:
            # turno: partir de las tandas que salen de verdad (si aún no hay plan de tandas) y cambiarlo un poco
            if td is None and cur_t and rnd.random() < 0.7: td = cur_t
            td = mueve_tandas(td, rnd)
        cand = (k, frozenset(po), cd, rl, al, td, pr, mi, ll)
        r = programa(*cand)
        g_ = llave(r)
        if r is not None and g_ <= cur_g:
            sin_mejora = 0 if g_ < cur_g else sin_mejora + 1
            cur, cur_g, cur_t = cand, g_, r["tandas"]
            if r["clave"] < best_c: best, best_c = cand, r["clave"]
            if g_ < best_g: best_g, best_gp = g_, cand
        else:
            sin_mejora += 1
        if sin_mejora > 400:
            sin_mejora = 0
            cur = (best_gp if tope is not None else best) if rnd.random() < 0.5 else arranque()
            r = programa(*cur); cur_g = llave(r); cur_t = r["tandas"] if r else None
    return best_c, semilla, best, (tope, best_g, best_gp)

def _trabajador(args):
    return busca(*args)

def en_paralelo(tareas):
    """Reparte trozos de búsqueda entre los procesos (con núcleos rápidos y lentos, trozos pequeños para
       que ninguno se quede esperando). El resultado no depende de quién haga cada trozo."""
    if NPROC <= 1:
        return [busca(*a) for a in tareas]
    try:
        import multiprocessing
        with multiprocessing.get_context("fork").Pool(NPROC) as pool:
            return list(pool.imap_unordered(_trabajador, tareas, chunksize=1))
    except (ImportError, ValueError, OSError):
        return [busca(*a) for a in tareas]
