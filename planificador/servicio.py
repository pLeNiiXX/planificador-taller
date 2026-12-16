# -*- coding: utf-8 -*-
"""Casos de uso del planificador: lo que hacen la línea de órdenes y el servidor, en un solo sitio.

    srv = Planificador(raiz)
    srv.catalogo()                    artículos que se pueden fabricar
    srv.ordenes_nuevas()              las dadas de alta, con su artículo y sus horas
    srv.alta({...})                   valida y guarda una orden nueva
    srv.importa(bytes, "hoja.xlsx")   valida y guarda todas las de una hoja (todas o ninguna)
    srv.baja("N003")                  quita una orden nueva (las del ERP no se pueden quitar desde aquí)
    srv.replanifica()                 calcula el plan, lo revisa y escribe plan.json, la web y los CSV

Todo lo que escribe pasa por un cerrojo (una operación a la vez) y se escribe de forma atómica. Los errores de
datos salen como ErrorConProblemas con archivo, fila y campo; el servidor los convierte en respuestas 422.
"""
from __future__ import annotations

import datetime
import io
import json
import pathlib
import threading
import time
from dataclasses import dataclass

from .config import Config, carga_config
from .datos.ejemplo import escribe_ejemplo
from .datos.repositorio import RepositorioCSV
from .datos.tablas import como_dicts, escribe_texto, filas_de_bytes
from .errores import ErrorOrden, NoEncontrado, Problema
from .informes import entregables, escribe
from .motor import Opciones, planifica
from .ordenes import nuevas
from .rutas import Rutas
from .validacion import texto as texto_validacion, valida

TAMANO_MAXIMO_HOJA = 5 * 1024 * 1024
FILAS_MAXIMAS_HOJA = 500


def _lee_json(ruta: pathlib.Path):
    with io.open(ruta, encoding="utf-8") as fh:
        return json.load(fh)


@dataclass
class Replanificacion:
    plan: dict
    resumen: str
    validacion: dict
    texto_validacion: str
    archivos: list
    segundos: float

    def a_dict(self) -> dict:
        v = self.validacion
        return {"ok": v["reglas_ok"], "dias": v["dias"], "huecos_h": v["huecos_antes_del_ultimo_dia_h"],
                "tarde": len(v["ordenes_necesarias_tarde"]), "errores": v["errores"], "segundos": round(self.segundos, 1),
                "ordenes": len(self.plan["ordenes"]), "nuevas": sum(1 for o in self.plan["ordenes"] if o.get("nueva")),
                "resumen": self.resumen}


class Planificador:
    def __init__(self, raiz: pathlib.Path):
        self.rutas = Rutas.de(raiz)
        self._cerrojo = threading.RLock()

    # ------------------------------------------------------------ lectura
    def config(self) -> Config:
        return carga_config(self.rutas.config)          # se relee cada vez: los cambios en el JSON se notan sin reiniciar

    def _repo(self, cfg: Config = None) -> RepositorioCSV:
        return RepositorioCSV(self.rutas.datos, cfg or self.config())

    def catalogo(self) -> list:
        return [a.resumen() for a in sorted(self._repo().catalogo().articulos.values(), key=lambda a: a.codigo)]

    def ordenes_nuevas(self) -> list:
        repo = self._repo()
        cat = repo.catalogo()
        out = []
        for o in repo.ordenes_nuevas():
            art = cat.busca(o.articulo)
            d = o.a_dict()
            d.update(descripcion=art.descripcion if art else "(ya no está en el catálogo)",
                     horas=round(art.horas(o.cantidad), 2) if art else None)
            out.append(d)
        return out

    # ------------------------------------------------------------ órdenes nuevas
    def _existentes(self, repo: RepositorioCSV) -> set:
        return repo.pedidos_erp() | {o.pedido for o in repo.ordenes_nuevas()}

    def alta(self, datos: dict, origen: str = "formulario") -> dict:
        with self._cerrojo:
            cfg = self.config(); repo = self._repo(cfg)
            sol = nuevas.valida(nuevas.normaliza_cabecera(datos or {}), cfg, repo.catalogo(), origen=origen)
            registro = nuevas.registra([sol], self._existentes(repo), origen)
            repo.guarda_ordenes_nuevas(repo.ordenes_nuevas() + registro)
            return registro[0].a_dict()

    def importa(self, contenido: bytes, nombre: str) -> list:
        """Todas las órdenes de una hoja (CSV o Excel .xlsx) o ninguna."""
        if len(contenido) > TAMANO_MAXIMO_HOJA:
            raise ErrorOrden([Problema(f"la hoja pasa de {TAMANO_MAXIMO_HOJA // (1024 * 1024)} MB", nombre)])
        filas = como_dicts(filas_de_bytes(contenido, nombre), nombre, nuevas.COLUMNAS_HOJA, ["articulo", "cantidad"])
        filas = [f for f in filas if any(f.values())]
        if len(filas) > FILAS_MAXIMAS_HOJA:
            raise ErrorOrden([Problema(f"la hoja tiene {len(filas)} órdenes; el máximo es {FILAS_MAXIMAS_HOJA}", nombre)])
        with self._cerrojo:
            cfg = self.config(); repo = self._repo(cfg)
            validas = nuevas.valida_varias(filas, cfg, repo.catalogo(), nombre)
            registro = nuevas.registra(validas, self._existentes(repo), "hoja")
            repo.guarda_ordenes_nuevas(repo.ordenes_nuevas() + registro)
            return [o.a_dict() for o in registro]

    def baja(self, pedido: str) -> dict:
        with self._cerrojo:
            repo = self._repo()
            actuales = repo.ordenes_nuevas()
            quitar = next((o for o in actuales if o.pedido == pedido), None)
            if quitar is None:
                if pedido in repo.pedidos_erp():
                    raise NoEncontrado(f"{pedido} viene del ERP: solo se pueden quitar las órdenes nuevas")
                raise NoEncontrado(f"no hay ninguna orden nueva {pedido}")
            repo.guarda_ordenes_nuevas([o for o in actuales if o.pedido != pedido])
            return quitar.a_dict()

    @staticmethod
    def plantilla() -> bytes:
        """CSV de ejemplo para importar órdenes nuevas desde una hoja."""
        manana = (datetime.date.today() + datetime.timedelta(days=21)).strftime("%d/%m/%Y")
        texto = ("articulo;cantidad;cliente;entrega\r\n"
                 f"MO-20;200;;\r\n"
                 f"BA-TOTE;150;Cliente de ejemplo;{manana}\r\n")
        return ("﻿" + texto).encode("utf-8")

    # ------------------------------------------------------------ plan
    def replanifica(self, op: Opciones = Opciones(), web: bool = True) -> Replanificacion:
        with self._cerrojo:
            t0 = time.time()
            cfg = self.config(); repo = self._repo(cfg)
            entrada = repo.lee_entrada()
            r = planifica(entrada, cfg, op)
            v = valida(r.plan, self.rutas.plan(op.optimista).name)
            nombre = self.rutas.plan(op.optimista)
            if op.max_dias and op.max_dias != cfg.max_dias_seguidos:
                nombre = nombre.with_name(nombre.stem + f"_max{op.max_dias}.json")
            escribe_texto(nombre, json.dumps(r.plan, ensure_ascii=False, indent=1))
            archivos = [nombre]
            if web and not op.optimista:
                archivos += escribe(entregables(r.plan, entrada, cfg), self.rutas.salida, self.rutas.web)
            return Replanificacion(r.plan, r.resumen, v.res, texto_validacion(v), archivos, time.time() - t0)

    def valida_guardado(self, optimista: bool = False):
        ruta = self.rutas.plan(optimista)
        if not ruta.exists():
            raise NoEncontrado(f"todavía no hay plan en {ruta}: ejecuta primero «planifica»")
        return valida(_lee_json(ruta), str(ruta))

    def web(self) -> list:
        """Vuelve a generar la web y los CSV desde el último plan guardado (sin volver a planificar)."""
        with self._cerrojo:
            ruta = self.rutas.plan(False)
            if not ruta.exists():
                raise NoEncontrado("todavía no hay plan: ejecuta primero «planifica»")
            cfg = self.config()
            plan = _lee_json(ruta)
            return escribe(entregables(plan, self._repo(cfg).lee_entrada(), cfg), self.rutas.salida, self.rutas.web)

    def ejemplo(self) -> list:
        with self._cerrojo:
            return escribe_ejemplo(self.rutas.datos)
