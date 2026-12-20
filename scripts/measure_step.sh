#!/usr/bin/env bash
# Run one measurement condition: stress on the host, RUNS_PER_STEP x RUN_SECONDS sampler runs in the guest.
# No system settings are changed here; the step's settings must already be applied.
#
# Usage: scripts/measure_step.sh STEP_ID LABEL [STRESS_CPUS]
#   STEP_ID     results folder name, e.g. step0
#   LABEL       config label stored in the toolkit metadata, e.g. step0_baseline
#   STRESS_CPUS taskset CPU list for stress-ng; empty or "none" = unpinned (Step 0)
# Env overrides: RUNS, SECONDS_PER_RUN, WARMUP_S, GUEST_WRAP (command prefix inside the guest, e.g. "chrt -f 80")
#   HW=1  hardware mode: FT232H + MCP3008 passed through to the guest (scripts/usb_passthrough.sh attach),
#         collect.py --mode hardware with the guest venv python; SPI_HZ (default 500000), TONE (default 37)
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
export LIBVIRT_DEFAULT_URI=qemu:///system

STEP=${1:?STEP_ID}; LABEL=${2:?LABEL}; STRESS_ON=${3:-none}
RUNS=${RUNS:-$RUNS_PER_STEP}; SECS=${SECONDS_PER_RUN:-$RUN_SECONDS}; WARMUP_S=${WARMUP_S:-30}
GUEST_WRAP=${GUEST_WRAP:-}
TONE=${TONE:-37}
HW=${HW:-0}; SPI_HZ=${SPI_HZ:-500000}
if [ "$HW" = 1 ]; then GPY=.venv/bin/python; MODE_ARGS="--mode hardware --spi-hz $SPI_HZ"; else GPY=python3; MODE_ARGS=""; fi
OUT=results/$STEP/$LABEL
[ -e "$OUT" ] && { echo "$OUT exists; refusing to overwrite"; exit 1; }
mkdir -p "$OUT/env" "$OUT/runs"
LOG=$OUT/measure.log
log(){ echo "[$(date +%T)] $*" | tee -a "$LOG"; }

KH="$HOME/.ssh/known_hosts.$GUEST_NAME"
IP=$(virsh domifaddr "$GUEST_NAME" --source lease | awk '/ipv4/{sub(/\/.*/,"",$4); print $4; exit}')
SSH=(ssh -o UserKnownHostsFile="$KH" -o ConnectTimeout=5 rt@"$IP")
SCP=(scp -q -o UserKnownHostsFile="$KH")
TK='~/partB/B_measurement_toolkit'

# ---------- temperature / frequency / throttle snapshot ----------
TEMPS=$OUT/temps.csv
echo "time,run,phase,x86_pkg_temp_C,TCPU_C,acpitz_C,pcore_avg_MHz,ecore_avg_MHz,pkg_throttle_count_cpu0" > "$TEMPS"
zone(){ for z in /sys/class/thermal/thermal_zone*; do [ "$(cat $z/type)" = "$1" ] && { awk '{printf "%.1f",$1/1000}' $z/temp; return; }; done; echo NA; }
avgmhz(){ local s=0 n=0; for c in $(seq "$1" "$2"); do s=$((s + $(cat /sys/devices/system/cpu/cpu$c/cpufreq/scaling_cur_freq))); n=$((n+1)); done; echo $((s / n / 1000)); }
# per-run scheduler / interrupt counters for the vCPU threads and their host CPUs (read-only, no sudo)
SCHED=$OUT/vcpu_sched.csv
echo "time,run,phase,thread,run_ns,wait_ns,timeslices,nonvoluntary_switches,irq_total_cpu3,irq_total_cpu6,loc_cpu3,loc_cpu6,timer_softirq_cpu3,timer_softirq_cpu6" > "$SCHED"
irqsum(){ awk -v c=$(( $1 + 2 )) 'NR>1 && $1 ~ /^[0-9]+:$/ {s+=$c} END{print s+0}' /proc/interrupts; }
loc(){ awk -v c=$(( $1 + 2 )) '$1=="LOC:"{print $c}' /proc/interrupts; }
tsoft(){ awk -v c=$(( $1 + 2 )) '$1=="TIMER:"{print $c}' /proc/softirqs; }
sched_snap(){ local q; q=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME" | head -1)
  for t in /proc/$q/task/*; do case "$(cat $t/comm)" in CPU*)
    echo "$(date -Is),$1,$2,\"$(cat $t/comm)\",$(tr ' ' ',' < $t/schedstat),$(awk '/nonvoluntary/{print $2}' $t/status),$(irqsum 3),$(irqsum 6),$(loc 3),$(loc 6),$(tsoft 3),$(tsoft 6)" >> "$SCHED";;
  esac; done; }
snap(){ echo "$(date -Is),$1,$2,$(zone x86_pkg_temp),$(zone TCPU),$(zone acpitz),$(avgmhz 0 7),$(avgmhz 8 15),$(cat /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count)" >> "$TEMPS"; }

# ---------- preflight checks ----------
log "step=$STEP label=$LABEL stress_cpus=$STRESS_ON runs=$RUNS x ${SECS}s warmup=${WARMUP_S}s guest_wrap='$GUEST_WRAP' guest=$IP"
[ "$(virsh domstate "$GUEST_NAME")" = "running" ] || [ "$(virsh domstate "$GUEST_NAME")" = "執行中" ] || { log "guest not running"; exit 1; }
TUNED_NOW=$(tuned-adm active | sed 's/.*: //')
[ "$TUNED_NOW" = "$TUNED_PROFILE" ] || { log "tuned is '$TUNED_NOW', expected '$TUNED_PROFILE'"; exit 1; }
AC=$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -1)
[ "$AC" = "1" ] || { log "AC adapter not online"; exit 1; }
pgrep -x stress-ng >/dev/null && { log "stress-ng already running"; exit 1; }
if [ "$HW" = 1 ]; then "${SSH[@]}" 'lsusb -d 0403:6014' >/dev/null || { log "HW=1 but no FT232H in the guest (usb_passthrough.sh attach)"; exit 1; }; fi

# ---------- record configuration (host + guest) ----------
{
  echo "## host"; uname -a; cat /proc/cmdline
  echo "tuned=$TUNED_NOW ppd_base=$(cat /etc/tuned/ppd_base_profile 2>/dev/null)"
  for s in irqbalance tuned tuned-ppd; do echo "$s=$(systemctl is-active $s)"; done
  echo "isolated=[$(cat /sys/devices/system/cpu/isolated)] nohz_full=[$(cat /sys/devices/system/cpu/nohz_full)]"
  echo "governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo)"
  for s in /sys/devices/system/cpu/cpu0/cpuidle/state*; do echo "cpuidle $(cat $s/name) disable=$(cat $s/disable)"; done
  for c in ${RT_CORES//,/ }; do echo "cpu$c cpuidle: $(for s in /sys/devices/system/cpu/cpu$c/cpuidle/state*; do printf '%s=%s ' "$(cat $s/name)" "$(cat $s/disable)"; done)"; done
  for c in $VCPU0_CPU $VCPU1_CPU; do f=/sys/devices/system/cpu/cpu$c/cpufreq; echo "cpu$c freq min=$(cat $f/scaling_min_freq) max=$(cat $f/scaling_max_freq) cur=$(cat $f/scaling_cur_freq) epp=$(cat $f/energy_performance_preference)"; done
  echo "## vcpupin"; virsh vcpupin "$GUEST_NAME"; echo "## emulatorpin"; virsh emulatorpin "$GUEST_NAME"; echo "## iothreads"; virsh iothreadinfo "$GUEST_NAME" 2>&1
  echo "## QEMU threads (policy, prio, affinity)"
  QPID=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME" | head -1)
  ps -T -o spid,cls,rtprio,psr,comm -p "$QPID"
  for t in /proc/$QPID/task/*; do echo "$(basename $t) $(cat $t/comm) affinity=$(taskset -cp $(basename $t) | sed 's/.*: //')"; done
} > "$OUT/env/host.txt" 2>&1
virsh dumpxml "$GUEST_NAME" > "$OUT/env/domain.xml"
"${SSH[@]}" "uname -a; cat /proc/cmdline; echo timerslack_ns=\$(cat /proc/self/timerslack_ns); nproc; cat /sys/devices/system/clocksource/clocksource0/current_clocksource; sha256sum $TK/sampler $TK/sampler.c" > "$OUT/env/guest.txt" 2>&1
"${SCP[@]}" scripts/a_metrics.py rt@"$IP":a_tools/a_metrics.py
"${SCP[@]}" scripts/guest_monitor.py rt@"$IP":a_tools/guest_monitor.py
"${SCP[@]}" scripts/guest_timerslack_exec.py rt@"$IP":a_tools/guest_timerslack_exec.py
GUEST_MON=${GUEST_MON:-1}   # per-second guest thread monitor on guest CPU0 (from Step 3b on)

# ---------- vCPU thread placement sampler (1 s) ----------
QPID=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME" | head -1)
MON_CPUS="16,17"   # monitors run on the LP-E housekeeping cores in every step
( echo "time,tid,comm,psr"
  while sleep 1; do ps -T -o spid=,comm=,psr= -p "$QPID" | awk -v t="$(date +%s)" '/CPU [0-9]+\/KVM/{print t","$1",\""$2" "$3"\","$4}'; done
) > "$OUT/vcpu_placement.csv" &
PLACE_PID=$!
taskset -cp "$MON_CPUS" "$PLACE_PID" >/dev/null
# per-second interrupts / softirqs on CPU 3,6, thermal throttle counters, vCPU schedstat
taskset -c "$MON_CPUS" python3 scripts/monitor_host.py "$OUT/monitor.jsonl" "$QPID" 3 6 &
MON_PID=$!

# ---------- stress ----------
read -ra STRESS_ARR <<< "$STRESS_ARGS"
STRESS_CMD=(stress-ng "${STRESS_ARR[@]}" --metrics-brief --timeout $((WARMUP_S + RUNS * (SECS + 20) + 60)))
[ "$STRESS_ON" != "none" ] && [ -n "$STRESS_ON" ] && STRESS_CMD=(taskset -c "$STRESS_ON" "${STRESS_CMD[@]}")
# NO_STRESS=1: diagnostic run without noise; a placeholder "sleep" keeps the same timing and flow
if [ "${NO_STRESS:-0}" = 1 ]; then STRESS_CMD=(sleep $((WARMUP_S + RUNS * (SECS + 20) + 60))); STRESS_ON="off"; fi
cleanup(){ kill "$PLACE_PID" "$MON_PID" 2>/dev/null || true; [ -n "${STRESS_PID:-}" ] && kill -INT "$STRESS_PID" 2>/dev/null && wait "$STRESS_PID" 2>/dev/null || true; }
trap cleanup EXIT
# cool down right before stress starts, so every condition starts from a similar temperature
COOLDOWN_C=${COOLDOWN_C:-52}
for i in $(seq 120); do
  t=$(zone x86_pkg_temp); t=${t%.*}
  [ "$t" -le "$COOLDOWN_C" ] && break; sleep 5
done
log "start temperature ${t}C (limit ${COOLDOWN_C}C, waited $(( (i - 1) * 5 ))s)"
snap 0 before_stress
log "stress: ${STRESS_CMD[*]}"
echo "${STRESS_CMD[*]}" > "$OUT/env/stress_cmd.txt"
"${STRESS_CMD[@]}" > "$OUT/stress-ng.log" 2>&1 &
STRESS_PID=$!
sleep 2; kill -0 "$STRESS_PID" || { log "stress-ng failed to start"; exit 1; }
if [ "$GUEST_MON" = 1 ]; then
  GMON_FILE="a_tools/gmon_${STEP}_${LABEL}.jsonl"
  GMON_PID=$("${SSH[@]}" "nohup taskset -c 0 python3 ~/a_tools/guest_monitor.py ~/$GMON_FILE > /dev/null 2>&1 < /dev/null & echo \$!")
  log "guest monitor pid $GMON_PID on guest CPU0"
fi
log "warmup ${WARMUP_S}s"; sleep "$WARMUP_S"

# ---------- measurement runs (collection only, analysis after stress stops) ----------
echo "run,host_start,guest_minus_host_s" > "$OUT/run_times.csv"
clock_offset(){ local h1 g h2; h1=$(date +%s.%N); g=$("${SSH[@]}" 'date +%s.%N'); h2=$(date +%s.%N); python3 -c "print(f'{$g - ($h1 + $h2) / 2:.4f}')"; }
for r in $(seq 1 "$RUNS"); do
  echo "$r,$(date +%s.%N),$(clock_offset)" >> "$OUT/run_times.csv"
  RUN=${LABEL}_r0$r
  snap "$r" before; sched_snap "$r" before
  log "run $r/$RUNS -> $RUN"
  "${SSH[@]}" "cd $TK && $GUEST_WRAP $GPY collect.py $MODE_ARGS --out runs/$STEP/$RUN --label $LABEL --repeat $r --rate $RATE_HZ --seconds $SECS --tone $TONE --notes 'hw=$HW step=$STEP stress_cpus=$STRESS_ON stress_args=$STRESS_ARGS guest_wrap=$GUEST_WRAP; host config in A results/$STEP/$LABEL/env'" >> "$LOG" 2>&1
  snap "$r" after; sched_snap "$r" after
done

sleep 2   # let the per-second monitor cover the end of the last run
kill -INT "$STRESS_PID"; wait "$STRESS_PID" || true; STRESS_PID=""
kill "$PLACE_PID" "$MON_PID" 2>/dev/null || true
if [ "$GUEST_MON" = 1 ]; then
  "${SSH[@]}" "kill $GMON_PID" || true
  "${SCP[@]}" rt@"$IP":"$GMON_FILE" "$OUT/guest_monitor.jsonl"
fi
snap 99 after_stress
log "stress stopped; analysing"

# ---------- analysis in the guest, copy back ----------
"${SSH[@]}" "cd $TK && for d in runs/$STEP/${LABEL}_r0*; do MPLCONFIGDIR=/tmp/mpl python3 analyze.py \$d > /dev/null && python3 ~/a_tools/a_metrics.py \$d > /dev/null || echo ANALYSIS_FAILED \$d; done; MPLCONFIGDIR=/tmp/mpl python3 compare.py runs/$STEP/${LABEL}_r0* --out runs/$STEP/${LABEL}_comparison > /dev/null" 2>&1 | tee -a "$LOG"
# copy only this label's runs (other labels of the same step live in the same guest folder)
"${SCP[@]}" -r rt@"$IP":"partB/B_measurement_toolkit/runs/$STEP/${LABEL}_r0*" rt@"$IP":"partB/B_measurement_toolkit/runs/$STEP/${LABEL}_comparison" "$OUT/runs/"

# ---------- summary table ----------
python3 scripts/summarize_label.py "$OUT" "$LABEL"
.venv/bin/python scripts/snr_excl_overrun.py "$OUT" || log "snr_excl_overrun failed" | tee -a "$LOG"
[ "$HW" = 1 ] && { scripts/hw_metrics.py "$OUT" | tee -a "$LOG" || log "hw_metrics failed"; }
python3 scripts/correlate_overruns.py "$OUT" "$LABEL" | tee -a "$LOG"
log "done: $OUT"
