#!/usr/bin/env bash
# Round 2 of Step 0 and Step 1 (main) with the current measurement procedure
# (cooldown to <= 52 C, per-second monitor, vCPU wait / IRQ records). Round 1 results are kept.
# 1) undo vCPU pinning -> Step 0 round 2   2) re-pin 0->3, 1->6 -> Step 1 round 2
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
ts(){ date +%T; }
cooldown(){ local t; for i in $(seq 120); do
  t=$(for z in /sys/class/thermal/thermal_zone*; do [ "$(cat $z/type)" = x86_pkg_temp ] && echo $(( $(cat $z/temp) / 1000 )); done; true)
  [ "$t" -le 52 ] && { echo "[$(ts)] cooldown done: ${t}C after $((i * 5))s"; return; }; sleep 5; done
  echo "[$(ts)] cooldown timeout: ${t}C"; }
affinity(){ local q; q=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME" | head -1)
  for t in /proc/$q/task/*; do case "$(cat $t/comm)" in CPU*) echo "  $(cat $t/comm): $(taskset -cp $(basename $t) | sed 's/.*: //')";; esac; done; }

echo "[$(ts)] undo vCPU pinning for Step 0"
virsh vcpupin "$GUEST_NAME" 0 0-17 --live --config
virsh vcpupin "$GUEST_NAME" 1 0-17 --live --config
affinity
cooldown
./scripts/measure_step.sh step0 step0_baseline_round2

echo "[$(ts)] re-apply Step 1 pinning"
virsh vcpupin "$GUEST_NAME" 0 "$VCPU0_CPU" --live --config
virsh vcpupin "$GUEST_NAME" 1 "$VCPU1_CPU" --live --config
affinity
virsh dumpxml "$GUEST_NAME" | sed -n '/<cputune>/,/<\/cputune>/p'
cooldown
./scripts/measure_step.sh step1 step1_vcpupin_round2 "$STRESS_CPUS"
python3 scripts/aggregate_summary.py
echo "[$(ts)] round 2 done"
