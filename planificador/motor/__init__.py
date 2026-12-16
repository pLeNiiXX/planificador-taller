# -*- coding: utf-8 -*-
"""Motor de planificación: reparte las órdenes de fabricación abiertas entre las personas, por día y hora.

API:
    from planificador.motor import planifica, Opciones
    resultado = planifica(entrada, cfg, Opciones(optimista=False))
    resultado.plan       # dict serializable (salida/plan.json)
    resultado.resumen    # texto para la consola

Fases (un módulo cada una):
    taller          reglas y calendario de cada persona
    demanda         prepara las órdenes, cuándo hace falta cada una y su prioridad
    material        reparte el stock por prioridad y avisa de lo que falta
    problema        tareas y precálculos que consulta el reparto
    reparto         el reparto en tiempo continuo y la búsqueda local (núcleo numérico)
    busqueda        búsqueda en dos fases y en paralelo, determinista
    comprobaciones  reglas duras del plan elegido
    salida          el plan como diccionario y su resumen
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from ..config import Config
from ..modelos import Entrada
from .busqueda import optimiza
from .comprobaciones import exige
from .demanda import analiza_demanda
from .material import controla_material
from .problema import Problema
from .salida import construye_plan, resumen
from .taller import Taller


@dataclass(frozen=True)
class Opciones:
    optimista: bool = False              # contar el material en camino como disponible
    intentos: Optional[int] = None       # repartos que prueba la búsqueda (si no, los de la configuración)
    semilla: Optional[int] = None
    procesos: Optional[int] = None       # si no, hasta 8 según los núcleos
    max_dias: Optional[int] = None       # días seguidos por operación (si no, el de la configuración)


@dataclass
class Resultado:
    plan: dict
    resumen: str


def procesos_por_defecto() -> int:
    return max(1, min(8, os.cpu_count() or 1))


def planifica(entrada: Entrada, cfg: Config, op: Opciones = Opciones()) -> Resultado:
    tl = Taller(cfg, op.max_dias)
    dm = analiza_demanda(entrada, tl)
    mt = controla_material(dm, tl, op.optimista)
    pb = Problema(tl, dm, mt)
    sol = optimiza(pb, op.intentos or cfg.intentos, op.semilla if op.semilla is not None else cfg.semilla,
                   op.procesos or procesos_por_defecto())
    exige(pb, sol.res)
    nuevas = {o.pedido for o in entrada.ordenes if o.nueva}
    plan = construye_plan(pb, sol, op.optimista, nuevas)
    return Resultado(plan, resumen(pb, sol, plan))


__all__ = ["planifica", "Opciones", "Resultado", "procesos_por_defecto"]
