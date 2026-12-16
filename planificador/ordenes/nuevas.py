# -*- coding: utf-8 -*-
"""Órdenes nuevas: las que se dan de alta en el planificador (formulario u hoja) y aún no están en el ERP.

Flujo: solicitud (lo que escribe la persona) -> valida() -> OrdenNueva (registro guardado) -> expande() -> Orden
con ruta y materiales del catálogo. Si la orden es para un cliente, también se crea su pedido de cliente
pendiente: así el motor la prioriza por su fecha de entrega, igual que un pedido que viniera del ERP.
"""
from __future__ import annotations

import datetime
import difflib
import re
from dataclasses import dataclass, asdict
from typing import Iterable, Optional

from ..config import Config
from ..datos.tablas import Celdas, Fila, a_fecha, a_numero, normaliza
from ..errores import ErrorOrden, Problema
from ..modelos import LineaMaterial, Orden, PasoRuta, PedidoCliente
from .catalogo import Catalogo

CANTIDAD_MAXIMA = 100_000
PREFIJO = "N"

# columnas que se aceptan en una hoja de órdenes nuevas (nombre canónico -> alias, ya normalizados)
COLUMNAS_HOJA = {
    "articulo": ("articulo", "codigo", "codigo_articulo", "referencia", "ref", "producto"),
    "cantidad": ("cantidad", "cant", "uds", "unidades", "qty"),
    "cliente": ("cliente", "nombre_cliente", "para"),
    "entrega": ("entrega", "fecha_entrega", "fecha", "fecha_de_entrega", "para_el", "plazo"),
}


@dataclass(frozen=True)
class OrdenNueva:
    """Registro guardado en datos/ordenes_nuevas.csv."""
    pedido: str
    articulo: str
    cantidad: float
    cliente: str
    entrega: datetime.date
    alta: datetime.datetime
    origen: str = "formulario"          # formulario | hoja | línea de órdenes

    def a_dict(self) -> dict:
        d = asdict(self)
        d["entrega"] = self.entrega.isoformat()
        d["alta"] = self.alta.isoformat(timespec="seconds")
        return d


@dataclass(frozen=True)
class SolicitudValida:
    articulo: str
    cantidad: float
    cliente: str
    entrega: datetime.date


def _fila(datos: dict, numero: int, origen: str) -> Fila:
    f = Fila({k: "" if v is None else str(v).strip() for k, v in datos.items()})
    f.numero, f.origen = numero, origen
    return f


def valida(datos: dict, cfg: Config, catalogo: Catalogo, numero: int = 1, origen: str = "formulario",
           celdas: Optional[Celdas] = None) -> Optional[SolicitudValida]:
    """Valida una solicitud {articulo, cantidad, cliente, entrega}. Acumula problemas en «celdas» (si se da) o
       lanza ErrorOrden. Devuelve None si hay problemas en esta solicitud."""
    propio = celdas is None
    C = celdas or Celdas()
    antes = len(C.problemas)
    f = _fila({k: datos.get(k) for k in COLUMNAS_HOJA}, numero, origen)

    codigo = C.texto(f, "articulo", maximo=40).upper()
    art = catalogo.busca(codigo) if codigo else None
    if codigo and art is None:
        parecidos = difflib.get_close_matches(codigo, catalogo.codigos(), n=2, cutoff=0.6)
        C.mal(f, "articulo", f"«{codigo}» no está en el catálogo" + (f" (¿{' o '.join(parecidos)}?)" if parecidos else ""))

    cantidad = C.numero(f, "cantidad", mayor_que=0, entero=True)
    if cantidad > CANTIDAD_MAXIMA:
        C.mal(f, "cantidad", f"no puede pasar de {CANTIDAD_MAXIMA:,}".replace(",", "."))

    cliente = C.texto(f, "cliente", obligatorio=False, maximo=80) or cfg.cliente_stock
    para_stock = cliente.strip().lower() == cfg.cliente_stock.lower()
    if para_stock:
        cliente = cfg.cliente_stock

    entrega = C.fecha(f, "entrega", obligatorio=not para_stock)
    if entrega is None and para_stock and not f.get("entrega"):
        entrega = cfg.hoy + datetime.timedelta(days=cfg.dias_entrega_stock)
    if entrega is not None:
        if entrega < cfg.hoy:
            C.mal(f, "entrega", f"el {entrega:%d/%m/%Y} es anterior a hoy ({cfg.hoy:%d/%m/%Y})")
        elif entrega > cfg.hoy + datetime.timedelta(days=730):
            C.mal(f, "entrega", "está a más de dos años vista")

    if len(C.problemas) > antes:
        if propio:
            raise ErrorOrden(C.problemas)
        return None
    return SolicitudValida(art.codigo, cantidad, cliente, entrega)


def valida_varias(filas: Iterable[dict], cfg: Config, catalogo: Catalogo, origen: str) -> list:
    """Todas o ninguna: si alguna fila falla, ErrorOrden con los problemas de todas."""
    C = Celdas()
    filas = list(filas)
    if not filas:
        raise ErrorOrden([Problema("la hoja no tiene ninguna orden", origen)])
    validas = [valida(f, cfg, catalogo, getattr(f, "numero", i), origen, C) for i, f in enumerate(filas, start=1)]
    if C.problemas:
        raise ErrorOrden(C.problemas, titulo=f"La hoja tiene problemas: no se ha añadido ninguna orden")
    return validas


def siguiente_pedido(existentes: Iterable[str]) -> str:
    n = max((int(m.group(1)) for p in existentes if (m := re.fullmatch(rf"{PREFIJO}(\d+)", p or ""))), default=0)
    return f"{PREFIJO}{n + 1:03d}"


def registra(solicitudes: list, existentes: Iterable[str], origen: str,
             ahora: Optional[datetime.datetime] = None) -> list:
    """Asigna número a cada solicitud válida: N001, N002… sin chocar con ninguna orden existente."""
    usados = set(existentes)
    ahora = (ahora or datetime.datetime.now()).replace(microsecond=0)
    out = []
    for s in solicitudes:
        p = siguiente_pedido(usados)
        usados.add(p)
        out.append(OrdenNueva(p, s.articulo, s.cantidad, s.cliente, s.entrega, ahora, origen))
    return out


def expande(o: OrdenNueva, catalogo: Catalogo, cfg: Config) -> tuple:
    """Orden con su ruta y materiales del catálogo, y su pedido de cliente si es para un cliente."""
    art = catalogo.busca(o.articulo)
    if art is None:
        raise ErrorOrden([Problema(f"«{o.articulo}» ya no está en el catálogo", "ordenes_nuevas.csv", campo="articulo")])
    q = o.cantidad
    orden = Orden(
        pedido=o.pedido, ot=o.pedido, articulo=art.codigo, descripcion=art.descripcion, cantidad=float(q), ud=art.ud,
        cliente=o.cliente, fecha=o.alta.strftime("%d/%m/%Y"), entrega=o.entrega.strftime("%d/%m/%Y"),
        ruta=tuple(PasoRuta(p.posicion, p.recurso, p.operacion, round(p.horas_por_100 * q / 100, 2)) for p in art.ruta),
        materiales=tuple(LineaMaterial(k, m.material, m.descripcion, round(m.cantidad_por_ud * q, 2), m.ud)
                         for k, m in enumerate(art.materiales, start=1)),
        nueva=True)
    pedido = None
    if o.cliente != cfg.cliente_stock:
        pedido = PedidoCliente(f"V-{o.pedido}", o.cliente, art.codigo, o.entrega, float(q))
    return orden, pedido


# ---------------------------------------------------------------- lectura del registro guardado
def de_fila(f: Fila, C: Celdas) -> Optional[OrdenNueva]:
    pedido = C.texto(f, "pedido")
    entrega = C.fecha(f, "entrega")
    try:
        alta = datetime.datetime.fromisoformat(f.get("alta", ""))
    except ValueError:
        C.mal(f, "alta", "fecha y hora de alta mal escrita"); alta = None
    q = C.numero(f, "cantidad", mayor_que=0)
    if not pedido or entrega is None or alta is None:
        return None
    return OrdenNueva(pedido, f.get("articulo", "").upper(), q, f.get("cliente", ""), entrega, alta,
                      f.get("origen", "") or "formulario")


CABECERA_REGISTRO = ["pedido", "articulo", "cantidad", "cliente", "entrega", "alta", "origen"]


def a_fila(o: OrdenNueva) -> list:
    q = int(o.cantidad) if o.cantidad == int(o.cantidad) else o.cantidad
    return [o.pedido, o.articulo, q, o.cliente, o.entrega.isoformat(), o.alta.isoformat(timespec="seconds"), o.origen]


def normaliza_cabecera(datos: dict) -> dict:
    """Admite claves con alias (p. ej. del JSON del formulario: «fecha_entrega»)."""
    out = {}
    for k, v in datos.items():
        nk = normaliza(k)
        for canon, alias in COLUMNAS_HOJA.items():
            if nk == canon or nk in alias:
                out.setdefault(canon, v)
    return out


__all__ = ["OrdenNueva", "SolicitudValida", "valida", "valida_varias", "registra", "expande", "siguiente_pedido",
           "COLUMNAS_HOJA", "CABECERA_REGISTRO", "a_fila", "de_fila", "normaliza_cabecera", "a_fecha", "a_numero"]
