# -*- coding: utf-8 -*-
"""Repositorio de datos en CSV (carpeta datos/): lee y valida las entradas del motor y guarda las órdenes nuevas.

Archivos (los mismos que exportaría un ERP):
  ordenes.csv, rutas.csv, materiales.csv     órdenes abiertas con su ruta y sus materiales
  articulos.csv                              proyección de stock por artículo
  stock.csv                                  stock por almacén y en camino (una columna por almacén)
  pedidos.csv                                pedidos de cliente pendientes
  secuencias.csv                             orden oficial de los pasos por artículo
  catalogo_*.csv                             artículos fabricables, rutas y materiales estándar (para órdenes nuevas)
  ordenes_nuevas.csv                         órdenes dadas de alta en el planificador

Todo problema se avisa con archivo, fila y campo, y se avisa de todos a la vez (ErrorDatos).
"""
from __future__ import annotations

import collections
import pathlib
import threading

from ..config import Config
from ..errores import ErrorDatos, Problema
from ..modelos import Articulo, Entrada, LineaMaterial, Orden, PasoRuta, PasoSecuencia, PedidoCliente
from ..ordenes import nuevas
from ..ordenes.catalogo import ArticuloFabricable, Catalogo, MaterialEstandar, PasoEstandar
from .tablas import Celdas, como_dicts, escribe_csv, filas_de_bytes, lee_tabla, normaliza

c = lambda *alias: tuple(alias)         # alias de columna (normalizados)

COL_ORDENES = {"pedido": c(), "ot": c(), "articulo": c(), "descripcion": c(), "cantidad": c(), "ud": c(),
               "cliente": c(), "fecha": c(), "entrega": c()}
COL_RUTAS = {"pedido": c(), "posicion": c(), "recurso": c(), "operacion": c(), "horas": c()}
COL_MATERIALES = {"pedido": c(), "posicion": c(), "articulo": c(), "descripcion": c(), "cantidad": c(), "ud": c()}
COL_ARTICULOS = {"codigo": c(), "descripcion": c(), "stock": c(), "pedidos_venta": c(), "consumo_mensual": c(),
                 "clase": c(), "necesidad_3_meses": c()}
COL_PEDIDOS = {"pedido": c(), "cliente": c(), "articulo": c(), "fecha_entrega": c(), "pendiente": c()}
COL_SECUENCIAS = {"articulo": c(), "paso": c(), "operacion": c(), "estado": c()}
COL_CAT_ART = {"articulo": c(), "descripcion": c(), "ud": c()}
COL_CAT_RUTA = {"articulo": c(), "posicion": c(), "recurso": c(), "operacion": c(), "horas_por_100": c()}
COL_CAT_MAT = {"articulo": c(), "posicion": c(), "material": c(), "descripcion": c(), "cantidad_por_ud": c(),
               "ud": c()}
COL_NUEVAS = {k: c() for k in nuevas.CABECERA_REGISTRO}


class RepositorioCSV:
    def __init__(self, carpeta: pathlib.Path, cfg: Config):
        self.carpeta = pathlib.Path(carpeta)
        self.cfg = cfg
        self._cerrojo = threading.RLock()       # las órdenes nuevas se leen y escriben de una en una

    def _tabla(self, nombre, columnas, opcional=False):
        return lee_tabla(self.carpeta / nombre, columnas, opcional=opcional)

    # ------------------------------------------------------------ entrada del motor
    def lee_entrada(self, con_nuevas: bool = True) -> Entrada:
        C, problemas = Celdas(), []

        def lee(nombre, columnas):
            try:
                return self._tabla(nombre, columnas)
            except ErrorDatos as e:
                problemas.extend(e.problemas)
                return []

        filas_o, filas_r, filas_m = lee("ordenes.csv", COL_ORDENES), lee("rutas.csv", COL_RUTAS), lee("materiales.csv", COL_MATERIALES)
        filas_a, filas_p, filas_s = lee("articulos.csv", COL_ARTICULOS), lee("pedidos.csv", COL_PEDIDOS), lee("secuencias.csv", COL_SECUENCIAS)
        stock, camino, descripciones = self._lee_stock(problemas)

        # ---- órdenes
        cab = {}
        for f in filas_o:
            p = C.texto(f, "pedido", maximo=40)
            if p in cab:
                C.mal(f, "pedido", f"el pedido {p} está repetido"); continue
            fecha, entrega = C.fecha(f, "fecha"), C.fecha(f, "entrega")
            cab[p] = dict(pedido=p, ot=f.get("ot", "") or p, articulo=C.texto(f, "articulo", maximo=40),
                          descripcion=f.get("descripcion", ""), cantidad=C.numero(f, "cantidad", mayor_que=0),
                          ud=f.get("ud", "") or "ud", cliente=C.texto(f, "cliente"),
                          fecha=fecha.strftime("%d/%m/%Y") if fecha else "",
                          entrega=entrega.strftime("%d/%m/%Y") if entrega else "")
        rutas, mats = collections.defaultdict(list), collections.defaultdict(list)
        for f in filas_r:
            p = f.get("pedido", "")
            if p not in cab:
                C.mal(f, "pedido", f"la orden {p or '(vacía)'} no está en ordenes.csv"); continue
            pos = int(C.numero(f, "posicion", minimo=0, entero=True))
            if any(r.posicion == pos for r in rutas[p]):
                C.mal(f, "posicion", f"la posición {pos} está repetida en la orden {p}")
            rutas[p].append(PasoRuta(pos, C.texto(f, "recurso"), C.texto(f, "operacion", maximo=200),
                                     C.numero(f, "horas", minimo=0)))
        for f in filas_m:
            p = f.get("pedido", "")
            if p not in cab:
                C.mal(f, "pedido", f"la orden {p or '(vacía)'} no está en ordenes.csv"); continue
            mats[p].append(LineaMaterial(int(C.numero(f, "posicion", minimo=0, entero=True)), C.texto(f, "articulo"),
                                         f.get("descripcion", ""), C.numero(f, "cantidad", minimo=0), f.get("ud", "") or "ud"))
        for f in filas_o:
            p = f.get("pedido", "")
            if p in cab and not rutas.get(p):
                C.mal(f, "pedido", f"la orden {p} no tiene ninguna operación en rutas.csv")
        ordenes = [Orden(**d, ruta=tuple(rutas[p]), materiales=tuple(mats[p])) for p, d in cab.items()]

        # ---- proyección por artículo
        articulos = {}
        for f in filas_a:
            cod = C.texto(f, "codigo", maximo=40)
            if cod.upper() in articulos:
                C.mal(f, "codigo", f"el artículo {cod} está repetido"); continue
            articulos[cod.upper()] = Articulo(
                cod, f.get("descripcion", ""), C.numero(f, "stock"), C.numero(f, "pedidos_venta", minimo=0),
                C.numero(f, "consumo_mensual", minimo=0), C.texto(f, "clase"), C.numero(f, "necesidad_3_meses"))

        # ---- pedidos de cliente
        pedidos = collections.defaultdict(list)
        for f in filas_p:
            fe = C.fecha(f, "fecha_entrega")
            ped = PedidoCliente(C.texto(f, "pedido"), C.texto(f, "cliente"), C.texto(f, "articulo"), fe,
                                C.numero(f, "pendiente", minimo=0))
            if fe:
                pedidos[ped.articulo.upper()].append(ped)

        secuencias = [PasoSecuencia(C.texto(f, "articulo"), int(C.numero(f, "paso", minimo=1, entero=True)),
                                    C.texto(f, "operacion", maximo=200), f.get("estado", "") or "sin confirmar")
                      for f in filas_s]

        problemas += C.problemas
        if problemas:
            raise ErrorDatos(problemas)

        if con_nuevas:
            nuevas_ord, nuevos_ped = self.ordenes_nuevas_expandidas(set(cab))
            ordenes += nuevas_ord
            for ped in nuevos_ped:
                pedidos[ped.articulo.upper()].append(ped)
        for v in pedidos.values():
            v.sort(key=lambda x: x.fecha_entrega)
        return Entrada(ordenes, articulos, dict(stock), camino, descripciones, dict(pedidos), secuencias)

    def _lee_stock(self, problemas: list):
        """stock.csv tiene una columna por almacén (las que no son articulo, descripcion ni en_camino)."""
        ruta = self.carpeta / "stock.csv"
        stock, camino, desc = collections.defaultdict(dict), {}, {}
        if not ruta.exists():
            problemas.append(Problema("no existe el archivo", "stock.csv"))
            return stock, camino, desc
        filas = [f for f in filas_de_bytes(ruta.read_bytes(), ruta.name) if any(x.strip() for x in f)]
        if not filas:
            problemas.append(Problema("el archivo está vacío", "stock.csv")); return stock, camino, desc
        cab = [x.strip() for x in filas[0]]
        bajas = [x.lower() for x in cab]
        if "articulo" not in bajas or "en_camino" not in bajas:
            problemas.append(Problema("faltan las columnas articulo y en_camino", "stock.csv", fila=0))
            return stock, camino, desc
        almacenes = [x for x in cab if x.lower() not in ("articulo", "descripcion", "en_camino")]
        for falta in [a for a in self.cfg.almacenes + (self.cfg.almacen_terminado,) if a not in almacenes]:
            problemas.append(Problema(f"falta la columna del almacén {falta} (config/taller.json)", "stock.csv", fila=0))
        mapa = {k: normaliza(k) for k in cab}
        C = Celdas()
        for f in como_dicts(filas, "stock.csv", {normaliza(k): () for k in cab}, ["articulo"]):
            a = C.texto(f, "articulo").upper()
            for al in almacenes:
                stock[a][al] = C.numero(f, mapa[al], defecto=0.0)
            camino[a] = C.numero(f, "en_camino", minimo=0, defecto=0.0)
            desc[a] = f.get("descripcion", "")
        problemas += C.problemas
        return stock, camino, desc

    # ------------------------------------------------------------ catálogo
    def catalogo(self) -> Catalogo:
        C = Celdas()
        arts = self._tabla("catalogo_articulos.csv", COL_CAT_ART, opcional=True)
        rutas = self._tabla("catalogo_rutas.csv", COL_CAT_RUTA, opcional=True)
        mats = self._tabla("catalogo_materiales.csv", COL_CAT_MAT, opcional=True)
        r, m = collections.defaultdict(list), collections.defaultdict(list)
        for f in rutas:
            r[f.get("articulo", "").upper()].append(PasoEstandar(int(C.numero(f, "posicion", minimo=0, entero=True)),
                                                                 C.texto(f, "recurso"), C.texto(f, "operacion", maximo=200),
                                                                 C.numero(f, "horas_por_100", minimo=0)))
        for f in mats:
            m[f.get("articulo", "").upper()].append(MaterialEstandar(int(C.numero(f, "posicion", minimo=0, entero=True)),
                                                                     C.texto(f, "material"), f.get("descripcion", ""),
                                                                     C.numero(f, "cantidad_por_ud", minimo=0), f.get("ud", "") or "ud"))
        out = {}
        for f in arts:
            cod = C.texto(f, "articulo", maximo=40)
            if not r.get(cod.upper()):
                C.mal(f, "articulo", f"{cod} no tiene ruta en catalogo_rutas.csv"); continue
            out[cod.upper()] = ArticuloFabricable(cod, f.get("descripcion", ""), f.get("ud", "") or "ud",
                                                  tuple(sorted(r[cod.upper()], key=lambda p: p.posicion)),
                                                  tuple(sorted(m[cod.upper()], key=lambda x: x.posicion)))
        if C.problemas:
            raise ErrorDatos(C.problemas)
        return Catalogo(out)

    # ------------------------------------------------------------ órdenes nuevas
    @property
    def _archivo_nuevas(self) -> pathlib.Path:
        return self.carpeta / "ordenes_nuevas.csv"

    def ordenes_nuevas(self) -> list:
        with self._cerrojo:
            C = Celdas()
            filas = self._tabla("ordenes_nuevas.csv", COL_NUEVAS, opcional=True)
            out = [o for o in (nuevas.de_fila(f, C) for f in filas) if o]
            if C.problemas:
                raise ErrorDatos(C.problemas)
            return out

    def guarda_ordenes_nuevas(self, ordenes: list):
        with self._cerrojo:
            escribe_csv(self._archivo_nuevas, nuevas.CABECERA_REGISTRO, [nuevas.a_fila(o) for o in ordenes])

    def pedidos_erp(self) -> set:
        try:
            return {f.get("pedido", "") for f in self._tabla("ordenes.csv", COL_ORDENES)}
        except ErrorDatos:
            return set()

    def ordenes_nuevas_expandidas(self, pedidos_erp: set) -> tuple:
        cat = self.catalogo()
        ords, peds, problemas = [], [], []
        for o in self.ordenes_nuevas():
            if o.pedido in pedidos_erp:
                problemas.append(Problema(f"la orden nueva {o.pedido} tiene el mismo número que una del ERP",
                                          "ordenes_nuevas.csv", campo="pedido")); continue
            orden, pedido = nuevas.expande(o, cat, self.cfg)
            ords.append(orden)
            if pedido:
                peds.append(pedido)
        if problemas:
            raise ErrorDatos(problemas)
        return ords, peds
