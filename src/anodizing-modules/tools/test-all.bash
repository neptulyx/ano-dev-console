#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
bundle="$root/calibration/src/anodizing-modules"
python_bin="${ANODIZING_PYTHON:-$root/.venv/bin/python}"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$root/src/anodizing-modules/app:$bundle/vendor/ur10e-handeye/src:$bundle/vendor/ur-pick-place/src:$bundle/vendor/charuco-realsense/src:$bundle/vendor/charuco-generator/src"
exec "$python_bin" -m pytest -q -p no:cacheprovider "$root/src/anodizing-modules/app/test" "$@"
