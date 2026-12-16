#!/usr/bin/env bash
# Banco de pruebas: datos, configuración, órdenes nuevas, motor (plan de referencia) y API local. Unos 15 s.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -W error::ResourceWarning -m unittest discover -s pruebas -t . "$@"
