#!/bin/bash
# Calandria Base en Mac: doble clic. La primera vez arma todo (tarda unos minutos).
# Para usar el nodo por Bluetooth, escribí su nombre en el archivo "nodo-bluetooth.txt" (ej.: MC2B_1a2b).
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Primera vez: preparando Calandria Base…"
  python3 -m venv .venv || { echo "Falta Python 3: bajalo de https://www.python.org/downloads/"; read -r; exit 1; }
  .venv/bin/pip install -q -r requirements.txt || { echo "No se pudo instalar. ¿Hay internet?"; read -r; exit 1; }
fi
ARGS=(--lan)
if [ -s nodo-bluetooth.txt ]; then ARGS+=(--ble "$(head -n1 nodo-bluetooth.txt | tr -d '[:space:]')"); fi
(sleep 4; open http://localhost:8323) &
# caffeinate: que la Mac no se duerma mientras la base está abierta (si no, se corta el Bluetooth).
caffeinate -is .venv/bin/python -m base "${ARGS[@]}" "$@"
