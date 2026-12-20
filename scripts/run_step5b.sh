#!/usr/bin/env bash
# Step 5b measurement: settle after the guest reboot, check host vCPU FIFO and the guest RT kernel, measure 5 x 60 s.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "[$(date +%T)] settling ${SETTLE_S:-180}s"; sleep "${SETTLE_S:-180}"
./scripts/step4b_vcpu_fifo.sh status | grep KVM
./scripts/step4b_vcpu_fifo.sh status | grep KVM | grep -c SCHED_FIFO | grep -qx 2 || { echo "vCPU FIFO not active; aborting"; exit 1; }
./scripts/step5b_guest_rt_kernel.sh status
./scripts/step3_irq_affinity.sh status | tail -1
GUEST_WRAP="sudo chrt -f 80 setpriv --reuid=rt --regid=rt --init-groups taskset -c 1 python3 /home/rt/a_tools/guest_timerslack_exec.py 1" \
  ./scripts/measure_step.sh step5 step5b_guest_rt "${STRESS_CPUS:-8-15}"
python3 scripts/aggregate_summary.py > /dev/null
