#!/usr/bin/env bash
# Calcula el plan, lo revisa y escribe la web (salida/planning.html) y los CSV.
# Opciones: las de «python3 -m planificador planifica» (--optimista, --intentos N, --max-dias N…).
# Para dar de alta órdenes desde el navegador: python3 -m planificador servidor
set -euo pipefail
cd "$(dirname "$0")"
[ -f datos/ordenes.csv ] || python3 -m planificador ejemplo
python3 -m planificador planifica "$@"
echo "Abre salida/planning.html en el navegador, o arranca el servidor: python3 -m planificador servidor"
