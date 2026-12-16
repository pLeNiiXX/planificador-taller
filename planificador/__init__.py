# -*- coding: utf-8 -*-
"""Planificador de taller: reparte las órdenes de fabricación abiertas entre las personas, por día y hora.

Capas (de dentro afuera):
    errores, config, modelos        tipos y validación, sin E/S de negocio
    datos                           lectura y escritura de CSV/Excel (repositorio)
    ordenes                         catálogo de fabricación y órdenes nuevas
    motor                           el planificador (puro: Entrada + Config -> plan)
    validacion, informes            revisión independiente del plan y entregables (web, CSV)
    servicio                        casos de uso con cerrojo y escrituras atómicas
    servidor, cli                   puertas de entrada (API HTTP local y línea de órdenes)
"""
__version__ = "2.0.0"
