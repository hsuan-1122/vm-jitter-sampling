#!/usr/bin/env bash
# Native reference: B's sampler run directly on the HOST (no VM in the loop), pinned to isolated CPU 7,
# SCHED_FIFO 80, timer slack 1 ns (same wrapper as Step 4a-1), same stress-ng on 8-15, 5 x 60 s.
# Run in YOUR terminal: FIFO needs sudo (asked once; refreshed with sudo -v before every run).
# The sampler process itself runs as you (setpriv drops back to your uid).
# Output: results/step_native/native_baseline/ (same layout as the VM steps, so aggregate_summary.py picks it up)
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
CPU=${CPU:-7}; RUNS=${RUNS:-5}; SECS=${SECS:-60}; WARMUP_S=${WARMUP_S:-30}; LABEL=${LABEL:-native_baseline}
# HW=1: FT232H + MCP3008 on the host (must NOT be passed through to the guest); SPI_HZ (default 500000), TONE (default 37)
HW=${HW:-0}; SPI_HZ=${SPI_HZ:-500000}; TONE=${TONE:-37}; MODE_ARGS=(); [ "$HW" = 1 ] && MODE_ARGS=(--mode hardware --spi-hz "$SPI_HZ")
TK=$PWD/partB/extracted/B_measurement_toolkit; PY=$PWD/.venv/bin/python
OUT=${OUT:-results/step_native/$LABEL}; [ -e "$OUT" ] && { echo "$OUT exists"; exit 1; }; mkdir -p "$OUT/runs" "$OUT/env"
TEMPS=$OUT/temps.csv; LOG=$OUT/measure.log
log(){ echo "[$(date +%T)] $*" | tee -a "$LOG"; }
zone(){ for z in /sys/class/thermal/thermal_zone*; do [ "$(cat $z/type)" = "$1" ] && { awk '{printf "%.1f",$1/1000}' $z/temp; return; }; done; echo NA; }
snap(){ echo "$(date -Is),$1,$2,$(zone x86_pkg_temp),$(cat /sys/devices/system/cpu/cpu$CPU/cpufreq/scaling_cur_freq),$(cat /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count)" >> "$TEMPS"; }
[ -x "$TK/sampler" ] || { echo "compile first: cc -O2 -std=c11 -Wall -Wextra -Wpedantic $TK/sampler.c -lm -o $TK/sampler"; exit 1; }
[ "$(tuned-adm active | sed 's/.*: //')" = "$TUNED_PROFILE" ] || { echo "tuned not $TUNED_PROFILE"; exit 1; }
[ "$(cat /sys/class/power_supply/A*/online | head -1)" = 1 ] || { echo "AC not online"; exit 1; }
pgrep -x stress-ng >/dev/null && { echo "stress-ng already running"; exit 1; }
[ "$HW" = 1 ] && { lsusb -d 0403:6014 >/dev/null || { echo "HW=1 but no FT232H on the host (usb_passthrough.sh detach?)"; exit 1; }; }
sudo -v
{ uname -a; cat /proc/cmdline; echo "isolated=[$(cat /sys/devices/system/cpu/isolated)]"
  echo "cpu$CPU cpuidle: $(for s in /sys/devices/system/cpu/cpu$CPU/cpuidle/state*; do printf '%s=%s ' "$(cat $s/name)" "$(cat $s/disable)"; done)"
  f=/sys/devices/system/cpu/cpu$CPU/cpufreq; echo "cpu$CPU freq min=$(cat $f/scaling_min_freq) max=$(cat $f/scaling_max_freq)"
  [ "$HW" = 1 ] && { lsusb -d 0403:6014; lsusb -t; }
  cc --version | head -1; sha256sum "$TK/sampler" "$TK/sampler.c"; virsh -c qemu:///system domstate "$GUEST_NAME"; } > "$OUT/env/host.txt" 2>&1
echo "time,run,phase,x86_pkg_temp_C,cpu${CPU}_kHz,pkg_throttle_count_cpu0" > "$TEMPS"
for i in $(seq 120); do t=$(zone x86_pkg_temp | cut -d. -f1); [ "$t" -le 52 ] && break; sleep 5; done
log "start temperature ${t}C; cpu=$CPU runs=$RUNS x ${SECS}s"
snap 0 before_stress
taskset -c "$STRESS_CPUS" stress-ng $STRESS_ARGS --metrics-brief --timeout $((WARMUP_S + RUNS * (SECS + 20) + 60)) > "$OUT/stress-ng.log" 2>&1 &
SP=$!; trap 'kill -INT $SP 2>/dev/null || true' EXIT
log "warmup ${WARMUP_S}s"; sleep "$WARMUP_S"
for r in $(seq 1 "$RUNS"); do
  RUN=${LABEL}_r0$r; sudo -v; snap "$r" before; log "run $r/$RUNS -> $RUN"
  sudo chrt -f 80 setpriv --reuid="$(id -u)" --regid="$(id -g)" --init-groups taskset -c "$CPU" \
    "$PY" scripts/guest_timerslack_exec.py 1 "$PY" "$TK/collect.py" "${MODE_ARGS[@]}" --out "$PWD/$OUT/runs/$RUN" --label "$LABEL" --repeat "$r" \
    --rate "$RATE_HZ" --seconds "$SECS" --tone "$TONE" --notes "hw=$HW native host cpu$CPU fifo80 slack1ns stress=$STRESS_CPUS" >> "$LOG" 2>&1
  snap "$r" after
done
kill -INT "$SP"; wait "$SP" || true; trap - EXIT; snap 99 after_stress
log "analysing"
for d in "$OUT"/runs/${LABEL}_r0*; do (cd "$TK" && MPLCONFIGDIR=/tmp/mpl "$PY" analyze.py "$OLDPWD/$d" > /dev/null) && "$PY" scripts/a_metrics.py "$d" > /dev/null; done
python3 scripts/summarize_label.py "$OUT" "$LABEL"
"$PY" scripts/snr_excl_overrun.py "$OUT"
[ "$HW" = 1 ] && scripts/hw_metrics.py "$OUT"
python3 scripts/aggregate_summary.py > /dev/null
log "done: $OUT"
