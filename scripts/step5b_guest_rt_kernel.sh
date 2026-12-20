#!/usr/bin/env bash
# Step 5b (guest only): boot the guest into Debian's PREEMPT_RT kernel (linux-image-rt-amd64).
# Runs over SSH; the guest user rt has passwordless sudo. Nothing on the host changes.
#   apply   back up /etc/default/grub, apt install linux-image-rt-amd64, set GRUB_DEFAULT to the RT entry
#           (by its menu id), update-grub, reboot guest, wait for SSH, status
#   revert  restore the grub backup (GRUB_DEFAULT=0 = normal kernel), update-grub, reboot guest.
#           The RT kernel package stays installed (remove: sudo apt-get remove linux-image-rt-amd64 linux-image-*-rt-amd64)
#   status  running kernel, /sys/kernel/realtime, CONFIG_HZ, PREEMPT model, cmdline
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
KH="$HOME/.ssh/known_hosts.$GUEST_NAME"
ip(){ virsh domifaddr "$GUEST_NAME" --source lease | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}'; }
G(){ ssh -o UserKnownHostsFile="$KH" -o ConnectTimeout=5 rt@"$(ip)" "$@"; }
wait_up(){ sleep 10; for i in $(seq 60); do G true 2>/dev/null && return; sleep 3; done; echo "guest did not come back"; exit 1; }
STAMP=$(date +%Y%m%d_%H%M%S)
mkdir -p configs/backup
case "${1:-status}" in
  apply)
    G "test -e /etc/default/grub.bak-step5b || sudo cp -a /etc/default/grub /etc/default/grub.bak-step5b"
    G "cat /etc/default/grub" > "configs/backup/guest_grub_before_step5b_$STAMP.txt"
    G "sudo DEBIAN_FRONTEND=noninteractive apt-get install -y linux-image-rt-amd64 2>&1 | tail -3"
    IDS=$(G "sudo cat /boot/grub/grub.cfg" | python3 scripts/grub_menu_id.py "${KPAT:-rt-amd64}" || true)
    SUB=${IDS%%>*}; ENTRY=${IDS#*>}
    [ -n "$ENTRY" ] && [ -n "$SUB" ] || { echo "RT menu entry not found"; exit 1; }
    echo "GRUB_DEFAULT -> $SUB>$ENTRY"
    G "sudo sed -i 's|^GRUB_DEFAULT=.*|GRUB_DEFAULT=\"$SUB>$ENTRY\"|' /etc/default/grub && grep ^GRUB_DEFAULT /etc/default/grub && sudo update-grub 2>&1 | tail -2"
    G "sudo systemctl reboot" || true
    wait_up; "$0" status ;;
  revert)
    G "sudo cp -a /etc/default/grub.bak-step5b /etc/default/grub && grep ^GRUB_DEFAULT /etc/default/grub && sudo update-grub 2>&1 | tail -2"
    G "sudo systemctl reboot" || true
    wait_up; "$0" status ;;
  status)
    G 'echo "kernel: $(uname -r) | $(uname -v)"; echo "realtime=$(cat /sys/kernel/realtime 2>/dev/null || echo absent)"; grep -E "^CONFIG_(HZ|PREEMPT_RT|PREEMPT)=" /boot/config-$(uname -r) | tr "\n" " "; echo; echo "cmdline: $(cat /proc/cmdline)"; dpkg -l "linux-image*" | awk "/^ii/{print \"  \" \$2, \$3}"' ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
