#!/usr/bin/env bash
# Lanzador para el dia de la defensa  -  Solemne 1 / Grupo 4
# Uso:   ./defensa.sh          arranca la demostracion
#        ./defensa.sh --check  solo verifica que todo este listo, sin arrancar
set -u
cd "$(dirname "$0")"

SOLO_CHECK=0
[ "${1:-}" = "--check" ] && SOLO_CHECK=1

echo "==============================================================="
echo "   Estacion de sensores - Grupo 4 - preparando demostracion"
echo "==============================================================="

# --- 1. pyserial -----------------------------------------------------------
if ! python3 -c "import serial" 2>/dev/null; then
  echo "  [X] Falta pyserial.   Instalalo con:   pip install pyserial"
  exit 1
fi
echo "  [OK] Python y pyserial"

# --- 2. Arduino conectado --------------------------------------------------
PUERTO=$(ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null | head -1)
if [ -z "$PUERTO" ]; then
  echo "  [X] No veo el Arduino."
  echo "      Revisa el cable USB (que no sea uno de solo carga) y repite."
  exit 1
fi
echo "  [OK] Arduino conectado en $PUERTO"

# --- 3. puerto serial libre ------------------------------------------------
OCUPA=$(fuser "$PUERTO" 2>/dev/null | tr -s ' ' | sed 's/^ *//;s/ *$//')
if [ -n "$OCUPA" ]; then
  PID1=${OCUPA%% *}
  QUIEN=$(ps -p "$PID1" -o comm= 2>/dev/null)
  echo "  [!] El puerto serial lo tiene tomado: ${QUIEN:-proceso} (pid $PID1)"
  echo "      Casi siempre es el Monitor Serie del IDE de Arduino."
  read -r -p "      Lo cierro ahora? [s/N] " R
  case "$R" in
    [sS]*) for p in $OCUPA; do kill "$p" 2>/dev/null; done; sleep 1; echo "      listo, cerrado." ;;
    *) echo "      Cierralo tu y vuelve a ejecutar ./defensa.sh"; exit 1 ;;
  esac
fi
echo "  [OK] Puerto serial disponible"

# --- 4. puerto web libre ---------------------------------------------------
if ss -ltn 2>/dev/null | grep -q ':8000 '; then
  PIDW=$(ss -ltnp 2>/dev/null | grep ':8000 ' | grep -oE 'pid=[0-9]+' | cut -d= -f2 | head -1)
  echo "  [!] El puerto web 8000 esta ocupado (pid ${PIDW:-?}): otra copia del monitor."
  read -r -p "      La cierro ahora? [s/N] " R
  case "$R" in
    [sS]*) kill "$PIDW" 2>/dev/null; sleep 1; echo "      listo, cerrada." ;;
    *) echo "      O arranca en otro puerto:   python3 monitor.py --web-port 8001"; exit 1 ;;
  esac
fi
echo "  [OK] Puerto web 8000 disponible"
echo "  [OK] Los CSV se guardan en: $(pwd)/datos"
echo

if [ "$SOLO_CHECK" = "1" ]; then
  echo "  TODO LISTO. Para arrancar la demostracion:   ./defensa.sh"
  echo "==============================================================="
  exit 0
fi

echo "  Arrancando. Se abre solo http://127.0.0.1:8000"
echo "  La primera fila llega a los ~4 s (el Arduino se reinicia al conectarse)."
echo "  Para terminar: Ctrl+C en esta misma ventana."
echo "==============================================================="
echo
exec python3 monitor.py
