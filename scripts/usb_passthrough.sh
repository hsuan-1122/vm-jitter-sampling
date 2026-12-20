#!/usr/bin/env bash
# Give the FT232H (VID 0403 / PID 6014) to rt-guest by vendor/product id (no sudo; user is in group libvirt).
#   attach  live-attach the device (not persistent: a VM restart drops it)   -> guest sees it, host does not
#   detach  live-detach it                                                    -> back to the host
#   status  host lsusb, the domain's hostdev entries, guest lsusb
# Only one FT232H may be connected: libvirt selects the device by VID/PID alone.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
XML=configs/udev/hostdev_ft232h.xml
KH="$HOME/.ssh/known_hosts.$GUEST_NAME"
G(){ ssh -o UserKnownHostsFile="$KH" -o ConnectTimeout=5 rt@"$(virsh domifaddr "$GUEST_NAME" --source lease | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}')" "$@"; }
attached(){ local x; x=$(virsh dumpxml "$GUEST_NAME"); grep -q "<vendor id='0x0403'/>" <<< "$x"; }   # no pipe: pipefail + grep -q = SIGPIPE
case "${1:-status}" in
  attach)
    n=$(lsusb -d 0403:6014 | wc -l)
    [ "$n" = 1 ] || { echo "expected exactly one FT232H on the host, found $n"; exit 1; }
    attached && { echo "already attached"; exit 0; }
    lsusb -t > "results/usb_topology_before_attach_$(date +%Y%m%d_%H%M%S).txt"   # record host controller / bus
    virsh attach-device "$GUEST_NAME" "$XML" --live
    sleep 2; "$0" status ;;
  detach)
    attached || { echo "not attached"; exit 0; }
    virsh detach-device "$GUEST_NAME" "$XML" --live
    sleep 2; "$0" status ;;
  status)
    echo "host:  $(lsusb -d 0403:6014 || echo 'no FT232H visible on host')"
    echo "domain hostdev: $(attached && echo attached || echo none)"
    echo "guest: $(G 'lsusb -d 0403:6014 || echo no FT232H visible in guest')" ;;
  *) echo "usage: $0 attach|detach|status"; exit 2 ;;
esac
