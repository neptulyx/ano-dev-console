#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BUNDLE="$ROOT/calibration/src/anodizing-modules"
VENV="${ANODIZING_VENV:-$ROOT/.venv}"
PORT="${ANODIZING_PORT:-8870}"
DATA_DIR="${ANODIZING_DATA_DIR:-$ROOT/.ui-data}"
OPEN_BROWSER="${ANODIZING_OPEN_BROWSER:-1}"
INSTALL=0
SERVER_ARGS=()

usage() {
  cat <<EOF
Usage: ./start-ui.sh [options] [console options]

  --port PORT      Set the console port. The default port is $PORT.
  --data-dir DIR   Set the data directory.
  --no-browser     Start the console without opening a browser.
  --install        Install the Python requirements.
  --help           Show this help.

Set ANODIZING_PYTHON to use a prepared Python interpreter.
Set ANODIZING_OFFLINE=1 to prevent pip from installing packages.
EOF
}

while (($#)); do
  case "$1" in
    --port|--data-dir)
      if (($# < 2)); then
        printf '%s requires a value.\n' "$1" >&2
        exit 2
      fi
      if [[ "$1" == --port ]]; then PORT="$2"; else DATA_DIR="$2"; fi
      shift 2 ;;
    --port=*) PORT="${1#*=}"; shift ;;
    --data-dir=*) DATA_DIR="${1#*=}"; shift ;;
    --no-browser) OPEN_BROWSER=0; shift ;;
    --install) INSTALL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; SERVER_ARGS+=("$@"); break ;;
    *) SERVER_ARGS+=("$1"); shift ;;
  esac
done

if [[ ! -f "$BUNDLE/app/anodizing_web/adapter.py" ]]; then
  printf 'Initialize the calibration submodule before you start the Dev console.\n' >&2
  exit 2
fi

PYTHON_BIN="${ANODIZING_PYTHON:-$VENV/bin/python}"
if [[ ! -x "$PYTHON_BIN" && -z "${ANODIZING_PYTHON:-}" && "${ANODIZING_OFFLINE:-0}" != 1 ]]; then
  python3 -m venv "$VENV"
  INSTALL=1
fi
if [[ ! -x "$PYTHON_BIN" ]]; then
  printf 'Set ANODIZING_PYTHON to the prepared Python interpreter.\n' >&2
  exit 2
fi
if ((INSTALL)); then
  if [[ "${ANODIZING_OFFLINE:-0}" == 1 ]]; then
    printf 'Install the Python requirements before you start the console in offline mode.\n' >&2
    exit 2
  fi
  "$PYTHON_BIN" -m pip install -r "$ROOT/environment/requirements.txt"
fi

mkdir -p "$DATA_DIR/boards"
cp -a --update=none "$BUNDLE/data/boards/." "$DATA_DIR/boards/" 2>/dev/null \
  || cp -an "$BUNDLE/data/boards/." "$DATA_DIR/boards/"

if [[ "$OPEN_BROWSER" == 1 ]] && command -v xdg-open >/dev/null; then
  xdg-open "http://localhost:$PORT/dev/" >/dev/null 2>&1 &
fi

export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/src/anodizing-modules/app:$BUNDLE/vendor/ur10e-handeye/src:$BUNDLE/vendor/ur-pick-place/src:$BUNDLE/vendor/charuco-realsense/src:$BUNDLE/vendor/charuco-generator/src${PYTHONPATH:+:$PYTHONPATH}"
exec "$PYTHON_BIN" -B -m anodizing_web.server --data-dir "$DATA_DIR" --port "$PORT" "${SERVER_ARGS[@]}"
