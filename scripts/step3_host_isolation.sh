#!/usr/bin/env bash
# Step 3 (host): CPU isolation boot parameters + irqbalance off. Needs sudo; takes effect after reboot.
#   apply   back up boot entry info, add kernel args to the DEFAULT entry, disable irqbalance
#   revert  remove the args, re-enable irqbalance (reboot afterwards)
#   status  show current cmdline, isolated/nohz_full CPUs, irqbalance state
# After rebooting into Step 3 run: scripts/step3_irq_affinity.sh apply
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
HK="${HOST_CPUS}"                       # 0,5,16,17
ISO="${RT_CORES}"                       # 3,4,6,7
ARGS="isolcpus=domain,managed_irq,$ISO nohz_full=$ISO rcu_nocbs=$ISO irqaffinity=$HK"
STAMP=$(date +%Y%m%d_%H%M%S)
# only the entry of the kernel that is running now; other kernels and the rescue entry stay untouched
KERNEL="${KERNEL:-/boot/vmlinuz-$(uname -r)}"
entries(){ sudo grubby --info=ALL | grep -E '^(index|kernel|args|title)='; }
mkdir -p configs/backup

case "${1:-status}" in
  apply)
    [ -e "$KERNEL" ] || { echo "no $KERNEL"; exit 1; }
    echo "target entry: $KERNEL"
    sudo grubby --info=ALL > "configs/backup/grubby_all_before_step3_$STAMP.txt"
    cat /proc/cmdline > "configs/backup/proc_cmdline_before_step3_$STAMP.txt"
    sudo cp -a /etc/default/grub "/etc/default/grub.bak-$STAMP"
    echo "--- all entries BEFORE"; entries
    sudo grubby --update-kernel="$KERNEL" --args="$ARGS"
    sudo grubby --info=ALL > "configs/backup/grubby_all_after_step3_$STAMP.txt"
    echo "--- all entries AFTER"; entries
    echo "--- diff (only the target entry's args should change)"
    diff "configs/backup/grubby_all_before_step3_$STAMP.txt" "configs/backup/grubby_all_after_step3_$STAMP.txt" || true
    sudo systemctl disable --now irqbalance
    echo "irqbalance: $(systemctl is-enabled irqbalance) / $(systemctl is-active irqbalance)"
    echo "Reboot, then: scripts/step3_irq_affinity.sh apply" ;;
  revert)
    sudo grubby --info=ALL > "configs/backup/grubby_all_before_step3_revert_$STAMP.txt"
    sudo grubby --update-kernel="$KERNEL" --remove-args="isolcpus nohz_full rcu_nocbs irqaffinity"
    sudo systemctl enable --now irqbalance
    echo "--- all entries"; entries
    echo "Reboot to finish reverting." ;;
  status)
    echo "cmdline: $(cat /proc/cmdline)"
    echo "isolated=[$(cat /sys/devices/system/cpu/isolated)] nohz_full=[$(cat /sys/devices/system/cpu/nohz_full)]"
    echo "irqbalance: $(systemctl is-enabled irqbalance 2>/dev/null) / $(systemctl is-active irqbalance 2>/dev/null)"
    echo "planned args: $ARGS"
    echo "target entry: $KERNEL (running kernel; other entries are not changed)" ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
