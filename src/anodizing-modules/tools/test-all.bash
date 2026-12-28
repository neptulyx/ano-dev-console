#!/usr/bin/env bash
# Run all offline tests of the console and the calibration submodule, about two minutes on 12 cores.
# With arguments, run only the console Python tests with these pytest arguments.
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
bundle="$root/calibration/src/anodizing-modules"
export ANODIZING_PYTHON="${ANODIZING_PYTHON:-$root/.venv/bin/python}"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$root/src/anodizing-modules/app:$bundle/vendor/ur10e-handeye/src:$bundle/vendor/ur-pick-place/src:$bundle/vendor/charuco-realsense/src:$bundle/vendor/charuco-generator/src"
console=("$ANODIZING_PYTHON" -m pytest -q -p no:cacheprovider "$root/src/anodizing-modules/app/test")
if (($#)); then
  exec "${console[@]}" "$@"
fi

check() {
  local name="$1" output
  shift
  if output="$("$@" 2>&1 9>&-)"; then
    printf '%s: %s\n' "$name" "$(grep -E '[0-9]+ passed' <<<"$output" | tail -n 1)"
  else
    printf '\n== %s failed ==\n%s\n' "$name" "$(tail -n 30 <<<"$output")"
    return 1
  fi
}

# The motion tests use real time. On a computer with flock, a second full run waits for the first one.
if command -v flock >/dev/null; then
  exec 9>"/tmp/anodizing-test-all-$(id -u).lock"
  flock -w 900 9 || { printf 'Another full test run did not end in 15 minutes.\n' >&2; exit 1; }
fi

failed=0
jobs=()
check 'console pages' npm --prefix "$root/src/anodizing-modules/operator-ui" test -- --reporter=dot & jobs+=($!)
check 'calibration pages' npm --prefix "$bundle/operator-ui" test -- --reporter=dot & jobs+=($!)
check 'console' "${console[@]}" & jobs+=($!)
"$bundle/tools/test-all.bash" 9>&- || failed=1
for job in "${jobs[@]}"; do
  wait "$job" || failed=1
done
if ((failed)); then
  printf '\nSome tests failed. Read the parts above.\n'
  exit 1
fi
printf '\nAll tests passed.\n'
