#!/usr/bin/env bash
# Step 3b: 3b-1 (guest sampler pinned to guest CPU1) -> apply guest isolation (guest reboot) -> wait -> 3b-2.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
SETTLE_S=${SETTLE_S:-180}      # wait after the guest reboots before measuring
export GUEST_WRAP="taskset -c 1"
ts(){ date +%T; }

echo "[$(ts)] === 3b-1: guest taskset -c 1"
./scripts/measure_step.sh step3b step3b1_guest_taskset "$STRESS_CPUS"

echo "[$(ts)] === apply guest isolation (3b-2)"
./scripts/step3b_guest_isolation.sh apply
echo "[$(ts)] guest is back; settling ${SETTLE_S}s"
sleep "$SETTLE_S"
./scripts/step3b_guest_isolation.sh status

echo "[$(ts)] === 3b-2: guest nohz_full/isolcpus/rcu_nocbs=1 + taskset -c 1"
./scripts/measure_step.sh step3b step3b2_guest_isolation "$STRESS_CPUS"
python3 scripts/aggregate_summary.py
echo "[$(ts)] step 3b done"
