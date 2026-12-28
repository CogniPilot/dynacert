#!/usr/bin/env bash
# Reproduce the RDD2 hover study. Run from anywhere; every step is memory-capped.
#
#   ./run.sh poles                 linearization, kR scan                    (seconds)
#   ./run.sh simulate [LEVEL]      switching-disturbance sim, default 10 %   (~1 min)
#   ./run.sh assess                which DynaCert methods apply, the cut     (~1 min)
#   ./run.sh scan [LEVEL ...]      compose search + rounding, no Lean        (minutes per level)
#   ./run.sh certify [MODEL]       full compose + Lean at the level in the .mo (~25 min)
#   ./run.sh validate [MODEL]      Monte Carlo, 1375 runs                    (~3 min)
#   ./run.sh all                   poles, simulate 10 and 3, scan 10..3, certify, validate
#
# MODEL is Rdd2Hover (default) or Rdd2HoverMotors.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
py=/usr/bin/python3                       # has the rumoca binding
mem="${STUDY_MEM:-6G}"                    # cap for the Python side; Lean is capped by bin/lake
export DYNACERT_WORKERS="${DYNACERT_WORKERS:-3}"
export DYNACERT_LEAN_MEMORY=0             # bin/lake does the capping
export PATH="$here/bin:$PATH"
mkdir -p "$here/work"

capped() { systemd-run --user --scope --quiet -p MemoryMax="$mem" -p MemorySwapMax=0 nice -n 10 "$@"; }

step="${1:-}"; shift || true
case "$step" in
  poles)    "$py" "$here/poles.py" "$@" ;;
  simulate) capped "$py" "$here/simulate.py" --level "${1:-10}" "${@:2}" ;;
  assess)   cd "$repo" && capped dynacert "examples/aerospace/${1:-Rdd2Hover}.mo" ;;
  scan)
    levels=("$@"); [[ ${#levels[@]} -gt 0 ]] || levels=(10 8 5 4.5 4 3.5 3)
    for lv in "${levels[@]}"; do
      capped env DYNACERT_TIMINGS=0 "$py" "$here/scan.py" "$lv" --round \
        > "$here/work/scan-$lv.log" 2>&1 || true
      grep -E '^(LEVEL|ROUND)' "$here/work/scan-$lv.log" || tail -3 "$here/work/scan-$lv.log"
    done ;;
  certify)
    cd "$repo" && capped dynacert "examples/aerospace/${1:-Rdd2Hover}.mo" compose --solver central \
      2>&1 | tee "$here/work/certify-${1:-Rdd2Hover}.log" ;;
  validate)
    cd "$repo" && capped dynacert "examples/aerospace/${1:-Rdd2Hover}.mo" montecarlo --T 12 \
      2>&1 | tee "$here/work/validate-${1:-Rdd2Hover}.log" ;;
  all)
    "$0" poles; "$0" simulate 10; "$0" simulate 3; "$0" scan; "$0" certify; "$0" validate ;;
  *) sed -n '2,12p' "$0"; exit 64 ;;
esac
