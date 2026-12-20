#!/usr/bin/env bash
# Copy partB/*.zip into the guest and unzip them under ~/partB/ (guest user rt).
# Can be re-run whenever partB/ is updated; each re-run replaces ~/partB/ in the guest.
# Undo: ssh into the guest and rm -rf ~/partB  (or scripts/destroy_guest.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system

KH="$HOME/.ssh/known_hosts.$GUEST_NAME"           # separate file, so re-creating the VM never touches ~/.ssh/known_hosts
SSH_OPTS=(-o UserKnownHostsFile="$KH" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5)

# 1. Find the guest IP from the libvirt DHCP lease (no guest agent needed)
IP=""
for _ in $(seq 60); do
  IP=$(virsh domifaddr "$GUEST_NAME" --source lease 2>/dev/null | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}')
  [ -n "$IP" ] && break; sleep 5
done
[ -n "$IP" ] || { echo "no IP for $GUEST_NAME"; exit 1; }
echo "guest IP: $IP"

# 2. Wait for SSH, then for cloud-init (packages) to finish
for _ in $(seq 60); do ssh "${SSH_OPTS[@]}" rt@"$IP" true 2>/dev/null && break; sleep 5; done
ssh "${SSH_OPTS[@]}" rt@"$IP" cloud-init status --wait

# 3. Copy the zips exactly as B delivered them, then unzip in the guest
ls partB/*.zip >/dev/null
ssh "${SSH_OPTS[@]}" rt@"$IP" 'rm -rf ~/partB && mkdir -p ~/partB'
scp "${SSH_OPTS[@]}" partB/*.zip rt@"$IP":partB/
ssh "${SSH_OPTS[@]}" rt@"$IP" 'cd ~/partB && for z in *.zip; do unzip -q -o "$z"; done && ls -l ~/partB'

# 4. Record what was copied
sha256sum partB/*.zip | tee "results/partB_pushed_$(date +%Y%m%d_%H%M%S).sha256"
