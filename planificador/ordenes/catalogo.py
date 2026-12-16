# -*- coding: utf-8 -*-
"""Catálogo de fabricación: qué se puede fabricar, con qué ruta estándar y qué materiales por unidad.

Es lo que en un ERP son el maestro de artículos, las rutas (gamas) y las listas de materiales (escandallos).
Con él, una orden nueva solo necesita artículo y cantidad: la ruta y los materiales salen de aquí.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class PasoEstandar:
    posicion: int
    recurso: str
    operacion: str
    horas_por_100: float


@dataclass(frozen=True)
class MaterialEstandar:
    posicion: int
    material: str
    descripcion: str
    cantidad_por_ud: float
    ud: str = "ud"


@dataclass(frozen=True)
class ArticuloFabricable:
    codigo: str
    descripcion: str
    ud: str
    ruta: tuple
    materiales: tuple

    def horas(self, cantidad: float) -> float:
        return sum(p.horas_por_100 * cantidad / 100 for p in self.ruta)

    def resumen(self) -> dict:
        return {"codigo": self.codigo, "descripcion": self.descripcion, "ud": self.ud,
                "horas_por_100": round(sum(p.horas_por_100 for p in self.ruta), 2),
                "ruta": [{"recurso": p.recurso, "operacion": p.operacion} for p in self.ruta],
                "materiales": [m.material for m in self.materiales]}


@dataclass(frozen=True)
class Catalogo:
    articulos: dict          # código en mayúsculas -> ArticuloFabricable

    def busca(self, codigo: str) -> Optional[ArticuloFabricable]:
        return self.articulos.get(str(codigo or "").strip().upper())

    def codigos(self) -> list:
        return sorted(a.codigo for a in self.articulos.values())

    def __len__(self) -> int:
        return len(self.articulos)
