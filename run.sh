#!/usr/bin/env bash
# Ejecuta la app: crea el entorno virtual, instala dependencias y arranca el servidor.
# Uso: ./run.sh            (macOS, Linux o Git Bash en Windows)
# Para terminar: Ctrl+C en esta terminal.
set -euo pipefail

cd "$(dirname "$0")"
VENV_DIR=".venv"
REQUIREMENTS="backend/requirements.txt"

# 1. Buscar Python 3.9 o superior
PYTHON=""
for candidate in python3 python py; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    PYTHON="$candidate"
    break
  fi
done
if [ -z "$PYTHON" ]; then
  echo "Error: se necesita Python 3.9 o superior (https://www.python.org/downloads/)." >&2
  exit 1
fi

# 2. Crear el entorno virtual la primera vez
if [ ! -d "$VENV_DIR" ]; then
  echo "Creando entorno virtual en $VENV_DIR..."
  "$PYTHON" -m venv "$VENV_DIR"
fi

# En Windows (Git Bash) el ejecutable está en Scripts/, en macOS/Linux en bin/
if [ -x "$VENV_DIR/bin/python" ]; then
  VENV_PYTHON="$VENV_DIR/bin/python"
else
  VENV_PYTHON="$VENV_DIR/Scripts/python.exe"
fi

# 3. Instalar dependencias solo si requirements.txt cambió desde la última instalación
STAMP="$VENV_DIR/.requirements-installed"
if [ ! -f "$STAMP" ] || ! cmp -s "$REQUIREMENTS" "$STAMP"; then
  echo "Instalando dependencias..."
  "$VENV_PYTHON" -m pip install --upgrade pip
  "$VENV_PYTHON" -m pip install -r "$REQUIREMENTS"
  cp "$REQUIREMENTS" "$STAMP"
fi

# 4. Arrancar el servidor (la primera vez descarga los modelos, ~480 MB)
echo "Iniciando la app en http://127.0.0.1:8000 (Ctrl+C para terminar)"
exec "$VENV_PYTHON" backend/server.py
