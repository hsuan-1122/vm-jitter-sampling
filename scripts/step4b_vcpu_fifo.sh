#!/usr/bin/env bash
# Step 4b (host): run the two vCPU threads of rt-guest as SCHED_FIFO (default priority 50).
#   apply   save current policies, then chrt -f -p PRIO on each "CPU n/KVM" thread   (needs sudo)
#   revert  back to SCHED_OTHER (chrt -o -p 0)                                       (needs sudo)
#   status  show policy/priority/CPU of every QEMU thread of the VM                   (no sudo)
# Not persistent: a VM restart creates new vCPU threads with SCHED_OTHER (that is also a full revert).
# Host RT throttling (kernel.sched_rt_runtime_us=950000 per 1000000) stays on and keeps 5% for other tasks.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
PRIO=${PRIO:-50}
Q=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME") || { echo "VM not running"; exit 1; }
vcpus(){ for t in /proc/$Q/task/*; do c=$(cat $t/comm); [[ $c == CPU\ */KVM ]] && echo "$(basename $t)"; done; }
show(){ for t in /proc/$Q/task/*; do tid=$(basename $t); printf '%-16s tid=%-7s %s psr=%s\n' "$(cat $t/comm)" "$tid" \
          "$(chrt -p $tid | sed 's/.*policy: //;s/.*priority: /prio=/' | paste -sd' ')" "$(sed 's/.*) //' $t/stat | awk '{print $37}')"; done; }
mkdir -p configs/backup
case "${1:-status}" in
  apply)
    show > "configs/backup/qemu_threads_sched_before_step4b_$(date +%Y%m%d_%H%M%S).txt"
    for tid in $(vcpus); do sudo chrt -f -p "$PRIO" "$tid"; done
    echo "rt throttling: $(cat /proc/sys/kernel/sched_rt_runtime_us)/$(cat /proc/sys/kernel/sched_rt_period_us)"
    show ;;
  revert)
    for tid in $(vcpus); do sudo chrt -o -p 0 "$tid"; done
    show ;;
  status) show ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
