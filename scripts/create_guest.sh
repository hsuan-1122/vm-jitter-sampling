#!/usr/bin/env bash
# Task 2b: create the Debian 13 guest in its Step 0 state (no pinning). Needs sudo for the image files.
# Undo: scripts/destroy_guest.sh
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system

URL_DIR=https://cloud.debian.org/images/cloud/trixie/latest
BASE=debian-13-generic-amd64.qcow2      # generic = standard linux-image-amd64 kernel
IMG_DIR=/var/lib/libvirt/images
DL=images                                # download folder (untrusted data, own directory)
PUBKEY=${PUBKEY:-$HOME/.ssh/id_ed25519.pub}

# 1. Download and verify the image
mkdir -p "$DL"
[ -f "$DL/$BASE" ] || curl -fL -o "$DL/$BASE" "$URL_DIR/$BASE"
curl -fL -o "$DL/SHA512SUMS" "$URL_DIR/SHA512SUMS"
( cd "$DL" && grep " $BASE\$" SHA512SUMS | sha512sum -c - )

# 2. Copy into libvirt's image dir (the base copy in $DL stays untouched) and grow the disk
sudo install -m 0644 "$DL/$BASE" "$IMG_DIR/$GUEST_NAME.qcow2"
sudo qemu-img resize "$IMG_DIR/$GUEST_NAME.qcow2" "${GUEST_DISK_GIB}G"

# 3. Render cloud-init user-data with this user's SSH public key
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
sed "s|__SSH_PUBKEY__|$(cat "$PUBKEY")|" configs/guest/user-data.tmpl > "$TMP/user-data"

# 4. Create the VM. Step 0: no <cputune>, no emulatorpin, no iothread pinning.
virt-install \
  --name "$GUEST_NAME" \
  --memory "$GUEST_MEM_MIB" \
  --vcpus "$GUEST_VCPUS" \
  --cpu host-passthrough \
  --os-variant "$GUEST_OS" \
  --import \
  --disk path="$IMG_DIR/$GUEST_NAME.qcow2",format=qcow2,bus=virtio \
  --network network=default,model=virtio \
  --graphics none \
  --console pty,target_type=serial \
  --cloud-init user-data="$TMP/user-data" \
  --noautoconsole

# 5. Save the Step 0 domain XML for the record
mkdir -p configs/domain
virsh dumpxml "$GUEST_NAME" > configs/domain/${GUEST_NAME}_step0.xml

# 6. Wait for boot + cloud-init, then copy partB/ into the guest (~rt/partB/)
scripts/push_partB.sh
