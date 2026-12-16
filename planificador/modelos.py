# -*- coding: utf-8 -*-
"""Modelos de las entradas del planificador: lo que sale del ERP (o de los CSV), ya validado y con tipos.

El motor trabaja sobre una Entrada completa. Ninguna clase de aquí lee archivos ni sabe de dónde vienen los datos:
eso es cosa del repositorio (planificador.datos).
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class PasoRuta:
    posicion: int
    recurso: str
    operacion: str
    horas: float              # horas teóricas de la orden entera

    def a_motor(self) -> dict:
        return {"pos": self.posicion, "tarea": str(self.posicion), "recurso": self.recurso, "op": self.operacion,
                "h": self.horas}


@dataclass(frozen=True)
class LineaMaterial:
    posicion: int
    articulo: str
    descripcion: str
    cantidad: float
    ud: str = "ud"

    def a_motor(self) -> dict:
        return {"pos": self.posicion, "art": self.articulo, "desc": self.descripcion, "cant": self.cantidad,
                "ud": self.ud}


@dataclass(frozen=True)
class Orden:
    """Orden de fabricación abierta, con su ruta y su lista de materiales."""
    pedido: str
    ot: str
    articulo: str
    descripcion: str
    cantidad: float
    ud: str
    cliente: str
    fecha: str                # dd/mm/aaaa, fecha de la orden
    entrega: str              # dd/mm/aaaa, entrega comprometida en la orden
    ruta: tuple = ()
    materiales: tuple = ()
    nueva: bool = False       # dada de alta en el planificador (no viene del ERP)

    def a_motor(self) -> dict:
        """Formato interno del motor (el mismo que usaba el JSON intermedio)."""
        return {"pedido": self.pedido, "ot": self.ot, "art": self.articulo, "desc": self.descripcion,
                "cantidad": self.cantidad, "ud": self.ud, "cliente_cod": "", "cliente": self.cliente,
                "fecha": self.fecha, "entrega": self.entrega,
                "materiales": [m.a_motor() for m in self.materiales],
                "ruta": [r.a_motor() for r in sorted(self.ruta, key=lambda r: r.posicion)], "nueva": self.nueva}


@dataclass(frozen=True)
class Articulo:
    """Proyección de stock de un artículo terminado."""
    codigo: str
    descripcion: str
    stock: float
    pedidos_venta: float
    consumo_mensual: float
    clase: str
    necesidad_3_meses: float

    @property
    def bajo_pedido(self) -> bool:
        return self.clase.lower().startswith("bajo")

    def a_motor(self) -> dict:
        st, pv, cm, nec = self.stock, self.pedidos_venta, self.consumo_mensual, self.necesidad_3_meses
        return {"codigo": self.codigo, "producto": self.descripcion, "stock": st, "pedv": pv, "cm12": cm,
                "cob_con": (st - pv) / cm if cm else None, "ruptura": st - pv, "clase": self.clase,
                "nec1": nec, "nec2": nec, "nec3": nec}


@dataclass(frozen=True)
class PedidoCliente:
    pedido: str
    cliente: str
    articulo: str
    fecha_entrega: datetime.date
    pendiente: float

    def a_motor(self) -> dict:
        return {"fecha": self.fecha_entrega.isoformat(), "pendiente": self.pendiente, "pedido": self.pedido,
                "cliente": self.cliente}


@dataclass(frozen=True)
class PasoSecuencia:
    articulo: str
    paso: int
    operacion: str
    estado: str               # «confirmada» o «sin confirmar»


@dataclass
class Entrada:
    """Todo lo que necesita el motor para planificar."""
    ordenes: list
    articulos: dict                                  # código (mayúsculas) -> Articulo
    stock: dict                                      # artículo (mayúsculas) -> {almacén: cantidad}
    camino: dict                                     # artículo (mayúsculas) -> cantidad en camino
    descripciones: dict                              # artículo (mayúsculas) -> descripción
    pedidos: dict                                    # artículo (mayúsculas) -> [PedidoCliente] por fecha
    secuencias: list = field(default_factory=list)   # [PasoSecuencia]

    def orden(self, pedido: str) -> Optional[Orden]:
        return next((o for o in self.ordenes if o.pedido == pedido), None)

    def secuencias_motor(self) -> list:
        return [{"Articulo": s.articulo, "Paso": str(s.paso), "Operacion": s.operacion, "Estado": s.estado}
                for s in self.secuencias]

    def stock_motor(self) -> dict:
        return {"stock": self.stock, "camino": self.camino, "desc": self.descripciones,
                "pedidos": {a: [p.a_motor() for p in ps] for a, ps in self.pedidos.items()},
                "secuencias": self.secuencias_motor()}
