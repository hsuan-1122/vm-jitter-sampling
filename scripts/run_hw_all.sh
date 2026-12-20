#!/usr/bin/env bash
# Hardware validation (FT232H + MCP3008, 1 kHz, tone on CH0), all conditions in one go. Run in YOUR terminal
# (sudo: native SCHED_FIFO and the Step 4b vCPU FIFO revert/re-apply; asked once, kept alive).
#
# Before: step3_irq_affinity.sh apply and step4b_vcpu_fifo.sh apply done; FT232H on the host (not attached).
# Conditions (5 x 60 s each, stress-ng args identical to the software steps), results in results/hw/:
#   1 native_hw          host CPU 7, FIFO 80, slack 1 ns, stress 8-15            (FT232H on the host)
#   2 hw_best            VM, Steps 0-5b as applied now (= software step5b_guest_rt) (FT232H passed through)
#   3 hw_best_noemupin   same, Step 2 off: emulatorpin 0-17 (libvirt default)
#   4 hw_step0           VM unpinned: vcpupin 0-17, emulatorpin 0-17, no vCPU FIFO, no guest wrap, stress unpinned
#   5 sw_step0           condition 4 in software mode (same-session software reference)
# Pinning changes are --live only (the persistent XML is untouched); the EXIT trap restores 0->3, 1->6,
# emulatorpin 1-2 and the vCPU FIFO, and gives the FT232H back to the host.
# ONLY=2,3 runs a subset (numbers above).
# TONE=400: generator frequency (default 37); labels get the suffix _400hz. The native run (1) is done LAST
# (after the FT232H is detached), so the VM conditions come first.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system
ONLY=${ONLY:-1,2,3,4,5}; want(){ [[ ",$ONLY," == *",$1,"* ]]; }
export TONE=${TONE:-37}; SFX=""; [ "$TONE" != 37 ] && SFX="_${TONE}hz"
BEST_WRAP='sudo chrt -f 80 setpriv --reuid=rt --regid=rt --init-groups taskset -c 1 python3 /home/rt/a_tools/guest_timerslack_exec.py 1'
LOGF=results/hw/run_hw_all_$(date +%Y%m%d_%H%M%S).log; mkdir -p results/hw
log(){ echo "[$(date +%T)] $*" | tee -a "$LOGF"; }

sudo -v
( while sleep 50; do sudo -n -v || exit; done ) & KEEP=$!
restore(){
  log "restore: vcpupin 0->$VCPU0_CPU 1->$VCPU1_CPU, emulatorpin $EMU_CPUS, vCPU FIFO, FT232H back to host"
  virsh vcpupin "$GUEST_NAME" 0 "$VCPU0_CPU" --live >/dev/null; virsh vcpupin "$GUEST_NAME" 1 "$VCPU1_CPU" --live >/dev/null
  virsh emulatorpin "$GUEST_NAME" "$EMU_CPUS" --live >/dev/null
  scripts/step4b_vcpu_fifo.sh apply | grep KVM | tee -a "$LOGF" || true
  scripts/usb_passthrough.sh detach >/dev/null 2>&1 || true
  kill "$KEEP" 2>/dev/null || true
}
trap restore EXIT

# ---------- preflight ----------
# host clock must not be slewing: a large chrony correction changes the CLOCK_MONOTONIC rate (up to 8.3 %)
off=$(chronyc tracking | awk '/System time/{print $4}')
python3 -c "import sys; sys.exit(abs(float('$off')) > 0.5)" || { log "host clock off NTP by ${off}s (chrony slewing) -> sudo chronyc makestep"; exit 1; }
[ "$(cat /sys/class/power_supply/A*/online | head -1)" = 1 ] || { log "AC adapter not plugged in"; exit 1; }
n=$(scripts/step3_irq_affinity.sh status 2>&1 | awk -F': ' '/RT cores/{print $2}')
[ "$n" = 0 ] || { log "IRQs on RT cores: $n -> run scripts/step3_irq_affinity.sh apply first"; exit 1; }
# capture first, then grep: with pipefail, 'cmd | grep -q' fails (SIGPIPE, rc 141) when grep exits early
st=$(scripts/step4b_vcpu_fifo.sh status)
[ "$(grep -c 'CPU [01]/KVM.*SCHED_FIFO' <<< "$st")" = 2 ] || { log "vCPU FIFO not set on both vCPUs -> scripts/step4b_vcpu_fifo.sh apply first"; exit 1; }
xml=$(virsh dumpxml "$GUEST_NAME"); if grep -q "<vendor id='0x0403'/>" <<< "$xml"; then scripts/usb_passthrough.sh detach; fi
[ "$(lsusb -d 0403:6014 | wc -l)" = 1 ] || { log "need exactly one FT232H on the host"; exit 1; }
# tone check on the host (3 s, no FIFO): the generator must be at TONE within 1 %
P=$(mktemp -d); .venv/bin/python partB/extracted/B_measurement_toolkit/collect.py --mode hardware --out "$P/runs/probe_r01" --label probe --rate "$RATE_HZ" --seconds 3 --tone "$TONE" >/dev/null
fest=$(scripts/hw_metrics.py "$P" 2>/dev/null | tr ' ' '\n' | awk -F= '$1=="f_est_hz"{print $2}')
# signal level check: DC ~ 1.65 V (code ~512) and amplitude ~ 1 V (code ~310, x0.97 after the RC), no drift
lvl=$(.venv/bin/python -c "
import numpy as np; a=np.loadtxt('$P/runs/probe_r01/samples.csv',delimiter=',',skiprows=1); t=a[:,1]*1e-9; y=a[:,4]
X=np.column_stack([np.ones_like(t),np.sin(2*np.pi*$fest*t),np.cos(2*np.pi*$fest*t)]); c=np.linalg.lstsq(X,y,rcond=None)[0]
h=len(y)//2; print(f'{c[0]:.0f} {np.hypot(c[1],c[2]):.0f} {abs(y[h:].mean()-y[:h].mean()):.0f}')")
rm -rf "$P"; read -r dc amp drift <<< "$lvl"
log "signal check: DC code $dc (expect ~512), amplitude $amp codes (expect ~300), DC drift $drift codes"
python3 -c "import sys; sys.exit(not (462 <= $dc <= 562 and 240 <= $amp <= 340 and $drift <= 10))" || { log "signal level/DC wrong: check generator output, 2 Vpp / 1.65 V (High-Z doubles the panel values) and the RC wiring"; exit 1; }
python3 -c "import sys; sys.exit(abs($fest/$TONE-1) > 0.01)" || { log "generator at ${fest} Hz, expected TONE=$TONE"; exit 1; }
log "tone check: ${fest} Hz (TONE=$TONE)"
log "start ONLY=$ONLY TONE=$TONE; $(uname -r); $(virsh emulatorpin "$GUEST_NAME" | tail -2 | head -1)"

if want 2 || want 3 || want 4 || want 5; then
  scripts/usb_passthrough.sh attach | tee -a "$LOGF"; sleep 5
fi
if want 2; then
  log "2/5 hw_best$SFX"; HW=1 GUEST_WRAP="$BEST_WRAP" scripts/measure_step.sh hw hw_best$SFX "$STRESS_CPUS" 2>&1 | tail -15 | tee -a "$LOGF"
fi
if want 3; then
  log "3/5 hw_best_noemupin (emulatorpin 0-17)"; virsh emulatorpin "$GUEST_NAME" 0-17 --live
  HW=1 GUEST_WRAP="$BEST_WRAP" scripts/measure_step.sh hw hw_best_noemupin$SFX "$STRESS_CPUS" 2>&1 | tail -15 | tee -a "$LOGF"
  virsh emulatorpin "$GUEST_NAME" "$EMU_CPUS" --live
fi
if want 4 || want 5; then
  log "Step 0 state: vCPU FIFO off, vcpupin 0-17, emulatorpin 0-17"
  scripts/step4b_vcpu_fifo.sh revert | grep KVM | tee -a "$LOGF"
  virsh vcpupin "$GUEST_NAME" 0 0-17 --live; virsh vcpupin "$GUEST_NAME" 1 0-17 --live; virsh emulatorpin "$GUEST_NAME" 0-17 --live
  want 4 && { log "4/5 hw_step0$SFX"; HW=1 scripts/measure_step.sh hw hw_step0$SFX none 2>&1 | tail -15 | tee -a "$LOGF"; }
  want 5 && { log "5/5 sw_step0"; scripts/measure_step.sh hw sw_step0$SFX none 2>&1 | tail -15 | tee -a "$LOGF"; }
fi
if want 1; then
  scripts/usb_passthrough.sh detach >/dev/null 2>&1 || true
  if [ "$(lsusb -d 0403:6014 | wc -l)" != 1 ]; then log "FT232H not back on the host"; exit 1; fi
  scripts/step4b_vcpu_fifo.sh apply >/dev/null; virsh vcpupin "$GUEST_NAME" 0 "$VCPU0_CPU" --live; virsh vcpupin "$GUEST_NAME" 1 "$VCPU1_CPU" --live; virsh emulatorpin "$GUEST_NAME" "$EMU_CPUS" --live
  log "1/5 native_hw$SFX"; HW=1 LABEL=native_hw$SFX OUT=results/hw/native_hw$SFX scripts/measure_native.sh 2>&1 | tee -a "$LOGF"
fi
log "all done"
