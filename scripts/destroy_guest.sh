#!/usr/bin/env bash
# Undo for scripts/create_guest.sh: remove the VM and its disk.
# The downloaded base image in images/ is kept; pass --purge to delete it too.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system

virsh destroy  "$GUEST_NAME" 2>/dev/null || true
virsh undefine "$GUEST_NAME" || true
sudo rm -f "/var/lib/libvirt/images/$GUEST_NAME.qcow2"
rm -f "$HOME/.ssh/known_hosts.$GUEST_NAME"      # guest SSH host key written by push_partB.sh
[ "${1:-}" = "--purge" ] && rm -rf images/
echo "removed $GUEST_NAME"
