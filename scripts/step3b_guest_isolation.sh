#!/usr/bin/env bash
# Step 3b-2 (guest only): isolate guest CPU 1 (vCPU1 = host CPU 6) with boot parameters. Runs over SSH;
# the guest user rt has passwordless sudo. Takes effect after the guest reboots (this script reboots it).
#   apply   back up /etc/default/grub (+ grub.d), add args to GRUB_CMDLINE_LINUX_DEFAULT, update-grub, reboot guest
#   revert  restore the backup, update-grub, reboot guest
#   status  guest cmdline, isolated / nohz_full CPUs
# The sampler must then run with GUEST_WRAP="taskset -c 1" (Step 3b-1 onward).
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
GARGS="nohz_full=1 isolcpus=domain,managed_irq,1 rcu_nocbs=1"
KH="$HOME/.ssh/known_hosts.$GUEST_NAME"
ip(){ virsh domifaddr "$GUEST_NAME" --source lease | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}'; }
G(){ ssh -o UserKnownHostsFile="$KH" -o ConnectTimeout=5 rt@"$(ip)" "$@"; }
wait_up(){ sleep 10; for i in $(seq 60); do G true 2>/dev/null && return; sleep 3; done; echo "guest did not come back"; exit 1; }
STAMP=$(date +%Y%m%d_%H%M%S)

case "${1:-status}" in
  apply)
    G "sudo cp -a /etc/default/grub /etc/default/grub.bak-step3b && sudo cp -a /etc/default/grub.d /etc/default/grub.d.bak-step3b"
    G "cat /etc/default/grub /etc/default/grub.d/*.cfg" > "configs/backup/guest_grub_before_step3b_$STAMP.txt"
    G "grep -h GRUB_CMDLINE_LINUX_DEFAULT /etc/default/grub.d/*.cfg 2>/dev/null && { echo 'a grub.d file overrides GRUB_CMDLINE_LINUX_DEFAULT; aborting'; exit 1; } || true"
    G "sudo sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=\"\(.*\)\"/GRUB_CMDLINE_LINUX_DEFAULT=\"\1 $GARGS\"/' /etc/default/grub && grep ^GRUB_CMDLINE_LINUX_DEFAULT /etc/default/grub && sudo update-grub 2>&1 | tail -2"
    G "sudo systemctl reboot" || true
    wait_up; "$0" status ;;
  revert)
    G "sudo cp -a /etc/default/grub.bak-step3b /etc/default/grub && grep ^GRUB_CMDLINE_LINUX_DEFAULT /etc/default/grub && sudo update-grub 2>&1 | tail -2"
    G "sudo systemctl reboot" || true
    wait_up; "$0" status ;;
  status)
    G 'echo "guest cmdline: $(cat /proc/cmdline)"; echo "isolated=[$(cat /sys/devices/system/cpu/isolated)] nohz_full=[$(cat /sys/devices/system/cpu/nohz_full)]"'
    echo "planned guest args: $GARGS" ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
