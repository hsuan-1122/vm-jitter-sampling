#!/usr/bin/env bash
# Step 6 (host): deep C-states off on the RT cores, fixed (maximum) frequency request on the vCPU cores.
#   C-states: on CPUs RT_CORES (3,4,6,7) disable every cpuidle state with exit latency > 1 us (C6, C10);
#             POLL and C1E stay enabled.
#   frequency: on the vCPU CPUs (3,6) set scaling_min_freq = scaling_max_freq (intel_pstate/HWP min = max;
#             turbo stays on). Governor, EPP and tuned (balanced) are left alone.
#   apply   save every value it touches to configs/backup/step6_before_<stamp>.txt, then write   (sudo)
#   revert  write the values from the latest backup back                                          (sudo)
#   status  show the current values                                                                (no sudo)
# Run-time only: a reboot also reverts everything.
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
CORES=${RT_CORES//,/ }; FCPUS="$VCPU0_CPU $VCPU1_CPU"; MAXLAT=${MAXLAT:-1}
SYS=/sys/devices/system/cpu
mkdir -p configs/backup
targets(){   # every sysfs file this step writes, with the value to write
  for c in $CORES; do for s in $SYS/cpu$c/cpuidle/state*; do
    [ "$(cat $s/latency)" -gt "$MAXLAT" ] && echo "$s/disable 1"; done; done
  for c in $FCPUS; do echo "$SYS/cpu$c/cpufreq/scaling_min_freq $(cat $SYS/cpu$c/cpufreq/scaling_max_freq)"; done; }
show(){
  for c in $CORES; do echo "cpu$c cpuidle: $(for s in $SYS/cpu$c/cpuidle/state*; do printf '%s(lat %sus)=%s ' "$(cat $s/name)" "$(cat $s/latency)" "$(cat $s/disable)"; done)"; done
  for c in $FCPUS; do f=$SYS/cpu$c/cpufreq; echo "cpu$c freq min=$(cat $f/scaling_min_freq) max=$(cat $f/scaling_max_freq) cur=$(cat $f/scaling_cur_freq) gov=$(cat $f/scaling_governor) epp=$(cat $f/energy_performance_preference)"; done
  echo "no_turbo=$(cat $SYS/intel_pstate/no_turbo) tuned=$(tuned-adm active | sed 's/.*: //') pkg_throttle=$(cat $SYS/cpu0/thermal_throttle/package_throttle_count)"; }
case "${1:-status}" in
  apply)
    B="configs/backup/step6_before_$(date +%Y%m%d_%H%M%S).txt"
    targets | while read -r f v; do echo "$f $(cat $f)"; done > "$B"
    echo "backup: $B"
    targets | while read -r f v; do echo "$v" | sudo tee "$f" > /dev/null; done
    show ;;
  revert)
    B=$(ls -t configs/backup/step6_before_*.txt | head -1); echo "restore from $B"
    while read -r f v; do echo "$v" | sudo tee "$f" > /dev/null; done < "$B"
    show ;;
  status) show ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
