# -*- coding: utf-8 -*-
"""Dónde vive cada cosa de un proyecto de planificación (una carpeta con config/, datos/ y salida/)."""
from __future__ import annotations

import pathlib
from dataclasses import dataclass

PAQUETE = pathlib.Path(__file__).resolve().parent
RAIZ_POR_DEFECTO = PAQUETE.parent


@dataclass(frozen=True)
class Rutas:
    raiz: pathlib.Path

    @classmethod
    def de(cls, raiz=None) -> "Rutas":
        return cls(pathlib.Path(raiz).resolve() if raiz else RAIZ_POR_DEFECTO)

    @property
    def config(self) -> pathlib.Path:
        return self.raiz / "config" / "taller.json"

    @property
    def datos(self) -> pathlib.Path:
        return self.raiz / "datos"

    @property
    def salida(self) -> pathlib.Path:
        return self.raiz / "salida"

    @property
    def web(self) -> pathlib.Path:
        """La web (app.js y app.css) va con el paquete: es parte del programa, no de los datos."""
        return self.raiz / "web" if (self.raiz / "web" / "app.js").exists() else RAIZ_POR_DEFECTO / "web"

    @property
    def ordenes_nuevas(self) -> pathlib.Path:
        return self.datos / "ordenes_nuevas.csv"

    def plan(self, optimista: bool = False) -> pathlib.Path:
        return self.salida / ("plan_optimista.json" if optimista else "plan.json")
