#!/usr/bin/env bash
# After a host reboot (no sudo): start the VM, wait for SSH, settle, then check every setting that must hold
# from Step 3 on. Afterwards the user must re-apply (sudo): scripts/step3_irq_affinity.sh apply (iwlwifi queues
# re-pin themselves to isolated CPUs at boot) and scripts/step4b_vcpu_fifo.sh apply (vCPU threads are new).
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
SETTLE_S=${SETTLE_S:-180}
KH="$HOME/.ssh/known_hosts.$GUEST_NAME"
[ "$(virsh domstate "$GUEST_NAME")" = running ] || virsh start "$GUEST_NAME"
for i in $(seq 60); do
  IP=$(virsh domifaddr "$GUEST_NAME" --source lease 2>/dev/null | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}')
  [ -n "$IP" ] && ssh -o UserKnownHostsFile="$KH" -o ConnectTimeout=3 rt@"$IP" true 2>/dev/null && break; sleep 3
done
echo "[$(date +%T)] guest up at $IP; settling ${SETTLE_S}s"; sleep "$SETTLE_S"
echo "== host"; scripts/step5a_preempt_full.sh status
scripts/step3_host_isolation.sh status | sed -n '2,3p'
scripts/step3_irq_affinity.sh status | tail -1
echo "tuned=$(tuned-adm active | sed 's/.*: //') AC=$(cat /sys/class/power_supply/AC0/online)"
echo "== VM pinning"; virsh vcpupin "$GUEST_NAME" | grep -E '^ *[0-9]'; virsh emulatorpin "$GUEST_NAME" | tail -2
scripts/step4b_vcpu_fifo.sh status | grep -E 'KVM'
echo "== guest"; ssh -o UserKnownHostsFile="$KH" rt@"$IP" 'echo "cmdline: $(cat /proc/cmdline)"; echo "isolated=[$(cat /sys/devices/system/cpu/isolated)] uptime: $(uptime)"; systemctl is-enabled apt-daily.timer'
