# -*- coding: utf-8 -*-
"""Errores del planificador.

Todos heredan de PlanificadorError, así que quien llama (la línea de órdenes, el servidor) puede capturarlos
juntos y enseñar un mensaje claro en vez de una traza. Los errores de datos llevan la lista de problemas con su
archivo, fila y campo: se avisa de todos a la vez, no del primero.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable, Optional


@dataclass(frozen=True)
class Problema:
    """Un problema concreto en una entrada: dónde está y qué pasa."""
    mensaje: str
    origen: str = ""             # archivo o formulario («ordenes.csv», «config/taller.json», «formulario»)
    fila: Optional[int] = None   # fila de datos (la 1 es la primera después de la cabecera) o línea del archivo
    campo: str = ""

    def __str__(self) -> str:
        donde = self.origen
        if self.fila is not None:
            donde += f", fila {self.fila}"
        if self.campo:
            donde += f", {self.campo}"
        return f"{donde}: {self.mensaje}" if donde else self.mensaje

    def a_dict(self) -> dict:
        return asdict(self)


class PlanificadorError(Exception):
    """Error esperado: algo de la configuración, los datos o una petición no es correcto."""


class ErrorConProblemas(PlanificadorError):
    """Error con uno o varios problemas localizados."""
    titulo = "Hay problemas"

    def __init__(self, problemas: Iterable[Problema], titulo: Optional[str] = None):
        self.problemas = list(problemas)
        if titulo:
            self.titulo = titulo
        super().__init__(self.texto())

    def texto(self, maximo: int = 20) -> str:
        lineas = [f"{self.titulo} ({len(self.problemas)}):"]
        lineas += [f"  - {p}" for p in self.problemas[:maximo]]
        if len(self.problemas) > maximo:
            lineas.append(f"  … y {len(self.problemas) - maximo} más")
        return "\n".join(lineas)


class ErrorConfig(ErrorConProblemas):
    titulo = "La configuración del taller no es válida"


class ErrorDatos(ErrorConProblemas):
    titulo = "Los datos de entrada tienen problemas"


class ErrorOrden(ErrorConProblemas):
    titulo = "La orden nueva no es válida"


class NoEncontrado(PlanificadorError):
    """Lo que se pide no existe (una orden, un archivo de salida)."""


class ErrorPlan(PlanificadorError):
    """El motor no ha podido hacer un plan que cumpla las reglas duras."""
