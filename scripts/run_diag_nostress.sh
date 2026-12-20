#!/usr/bin/env bash
# Revert guest isolation (3b-2 -> 3b-1 base), settle, then a no-stress diagnostic in 3b-1 conditions.
set -euo pipefail
cd "$(dirname "$0")/.."
ts(){ date +%T; }
echo "[$(ts)] revert guest isolation"
./scripts/step3b_guest_isolation.sh revert
echo "[$(ts)] settling ${SETTLE_S:-180}s"; sleep "${SETTLE_S:-180}"
./scripts/step3b_guest_isolation.sh status
NO_STRESS=1 RUNS=3 GUEST_WRAP="taskset -c 1" ./scripts/measure_step.sh step3b step3b1_nostress_diag none
python3 scripts/aggregate_summary.py
echo "[$(ts)] done"
