# -*- coding: utf-8 -*-
"""Fase 5 del motor: búsqueda multiarranque + búsqueda local, en dos fases y en varios procesos.

Los trozos de búsqueda son siempre 32 y cada uno tiene su semilla: el plan no depende de cuántos procesos haya
ni del orden en que acaben. Con la misma entrada, la misma semilla y los mismos intentos, el mismo plan.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..errores import ErrorPlan
from . import reparto
from .problema import Problema

TROZOS = 32


@dataclass
class Solucion:
    res: dict                 # salida de reparto.programa() del mejor plan
    parametros: tuple         # parámetros del reparto que lo dieron
    intentos: int
    semilla: int
    procesos: int


def optimiza(pb: Problema, intentos: int, semilla: int, procesos: int = 1) -> Solucion:
    reparto.fija_contexto(pb, procesos)
    programa, INICIAL, N_AUT = reparto.programa, pb.INICIAL, pb.N_AUT
    INTENTOS, SEMILLA = int(intentos), int(semilla)

    res = programa(*INICIAL)
    if res is None:
        raise ErrorPlan("el reparto no ha podido colocar todas las tareas")
    # semillas de turno: estructuras con más relevos posibles en la máquina (cuenta rápida, menos de un segundo)
    SEMILLAS_TURNO = []
    for _e in reparto.estructuras_turno():
        _s = reparto.semilla_de(_e)
        if all(_s[5] != x[0][5] or _s[0] != x[0][0] for x in SEMILLAS_TURNO):
            SEMILLAS_TURNO.append((_s, N_AUT - _e["n"]))
    # fase 1 (40 %): la mitad de los trozos, arranques variados; la otra mitad, sembrados con un turno y con tope de
    # órdenes seguidas (el de la estructura más una)
    por1 = max(1, (2 * INTENTOS) // (5 * TROZOS)); por2 = max(1, (3 * INTENTOS) // (5 * TROZOS))
    fase1 = []
    for w in range(TROZOS):
        if SEMILLAS_TURNO and w % 2 == 1:
            sd, tp = SEMILLAS_TURNO[(w // 2) % len(SEMILLAS_TURNO)]
            fase1.append((SEMILLA * 1000 + w, por1, sd, tp + 1))
        else:
            fase1.append((SEMILLA * 1000 + w, por1, None, None))
    r1 = sorted(reparto.en_paralelo(fase1), key=lambda x: x[1])   # por semilla: no depende del orden de llegada
    c1, s1, b1, _ = min(r1, key=lambda x: (x[0], x[1]))
    seg1 = c1[4] if len(c1) > 4 else None
    # fase 2 (60 %): la mitad sigue desde el mejor plan; la otra mitad sigue arreglando los huecos de los mejores
    # turnos de la fase 1 (con su tope), por si alguno llega a cero huecos con menos órdenes seguidas
    topados = sorted((x[3] for x in r1 if x[3][0] is not None), key=lambda z: (z[1], z[0]))
    fase2 = []
    for w in range(TROZOS):
        if topados and w % 2 == 1:
            tp, _, bp = topados[(w // 2) % min(len(topados), 4)]
            fase2.append((SEMILLA * 1000 + TROZOS + w, por2, bp, tp))
        elif w % 4 == 2 and seg1:
            fase2.append((SEMILLA * 1000 + TROZOS + w, por2, b1, seg1 - 1))   # una orden seguida menos, si se puede
        else:
            fase2.append((SEMILLA * 1000 + TROZOS + w, por2, b1, None))
    r2 = reparto.en_paralelo(fase2)
    mejor_c, _, mejor, _ = min(r1 + r2, key=lambda x: (x[0], x[1]))
    r = programa(*mejor)
    parametros = INICIAL
    if r is not None and r["clave"] <= res["clave"]:
        res = r; parametros = mejor
    return Solucion(res, parametros, INTENTOS, SEMILLA, reparto.NPROC)
