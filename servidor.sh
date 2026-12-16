#!/usr/bin/env bash
# Abre el planificador en http://127.0.0.1:8765/ (web + alta de órdenes nuevas). Ctrl+C para parar.
set -euo pipefail
cd "$(dirname "$0")"
[ -f datos/ordenes.csv ] || python3 -m planificador ejemplo
exec python3 -m planificador servidor "$@"
