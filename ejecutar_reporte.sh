#!/bin/bash
# Wrapper para el cron job de las 08:00.
# Cron entry:  0 8 * * * /home/user/Ventas-Suplementos/ejecutar_reporte.sh

set -euo pipefail

SCRIPT_DIR="/home/user/Ventas-Suplementos"
LOG="$SCRIPT_DIR/reporte.log"

echo "--- $(date '+%Y-%m-%d %H:%M:%S') ejecutar_reporte.sh iniciado ---" >> "$LOG"

cd "$SCRIPT_DIR"
/usr/bin/python3 "$SCRIPT_DIR/generar_reporte.py" >> "$LOG" 2>&1

echo "--- $(date '+%Y-%m-%d %H:%M:%S') ejecutar_reporte.sh finalizado ---" >> "$LOG"
