#!/usr/bin/env bash
# Task 2a: install KVM/libvirt + measurement tools on the Fedora host. Needs sudo.
# Undo: see LOG.md (dnf history undo <ID>, gpasswd -d, restore /etc/group backup).
set -euo pipefail
STAMP=$(date +%Y%m%d)

# 1. Back up the group files before usermod changes them
sudo cp -a /etc/group   /etc/group.bak-$STAMP
sudo cp -a /etc/gshadow /etc/gshadow.bak-$STAMP

# 2. Install packages
sudo dnf install -y qemu-kvm libvirt virt-install rt-tests stress-ng numactl hwloc xorriso

# 3. Start libvirt's modular daemons (Fedora default) via socket activation
for d in qemu network storage nodedev nwfilter secret interface; do
  sudo systemctl enable --now virt${d}d.socket virt${d}d-ro.socket virt${d}d-admin.socket
done

# 4. Let this user manage qemu:///system without sudo (takes effect after re-login)
sudo usermod -aG libvirt "$USER"

# 5. Default NAT network
sudo virsh -c qemu:///system net-info default >/dev/null 2>&1 || { echo "no default network"; exit 1; }
sudo virsh -c qemu:///system net-start default 2>/dev/null || true
sudo virsh -c qemu:///system net-autostart default

# 6. Record the dnf transaction ID (needed for undo)
dnf history list 2>/dev/null | head -5
