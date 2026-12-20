#!/usr/bin/env bash
# Step 5a (host): preemption model lazy -> full via the boot parameter preempt=full.
# (Run-time switching through /sys/kernel/debug/sched/preempt is blocked by kernel lockdown=integrity,
#  which Secure Boot enables; see LOG.md.) Only the entry of the running kernel is changed.
#   apply   back up all boot entries, add preempt=full to the running kernel's entry   (sudo; then reboot)
#   revert  remove preempt=full from that entry                                         (sudo; then reboot)
#   status  cmdline + the kernel's own boot message "Dynamic Preempt: <mode>"           (no sudo)
set -euo pipefail
cd "$(dirname "$0")/.."
KERNEL="${KERNEL:-/boot/vmlinuz-$(uname -r)}"
STAMP=$(date +%Y%m%d_%H%M%S)
mkdir -p configs/backup
entries(){ sudo grubby --info=ALL | grep -E '^(index|kernel|args)='; }
case "${1:-status}" in
  apply)
    [ -e "$KERNEL" ] || { echo "no $KERNEL"; exit 1; }
    echo "target entry: $KERNEL"
    sudo grubby --info=ALL > "configs/backup/grubby_all_before_step5a_$STAMP.txt"
    sudo grubby --update-kernel="$KERNEL" --args="preempt=full"
    sudo grubby --info=ALL > "configs/backup/grubby_all_after_step5a_$STAMP.txt"
    echo "--- diff (only the target entry's args should change)"
    diff "configs/backup/grubby_all_before_step5a_$STAMP.txt" "configs/backup/grubby_all_after_step5a_$STAMP.txt" || true
    echo "--- all entries"; entries
    echo "Reboot to activate." ;;
  revert)
    sudo grubby --info=ALL > "configs/backup/grubby_all_before_step5a_revert_$STAMP.txt"
    sudo grubby --update-kernel="$KERNEL" --remove-args="preempt"
    echo "--- all entries"; entries
    echo "Reboot to finish reverting." ;;
  status)
    echo "cmdline: $(cat /proc/cmdline)"
    echo "boot log: $(journalctl -k -b --no-pager 2>/dev/null | grep -o 'Dynamic Preempt: .*' | head -1)"
    echo "lockdown: $(cat /sys/kernel/security/lockdown)" ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
