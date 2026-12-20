#!/usr/bin/env bash
# Diagnostic (not a step): record KVM VM exits of rt-guest with perf during 2 x 60 s runs in 3b-1 conditions
# (host Step 3 + guest taskset -c 1, stress on 8-15). Run in YOUR terminal: it asks for the sudo password once.
# Needs: sudo dnf install perf (turbostat is in kernel-tools, already installed). Changes no settings.
# perf and turbostat run on host CPUs 16,17; turbostat logs the SMI count (MSR 0x34) of CPU 16 every second.
# Output: results/diag_kvm/perf.data (+ reports), results/step3b/diag_kvmexit/ (normal measurement folder)
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
command -v perf >/dev/null || { echo "perf not installed (sudo dnf install perf)"; exit 1; }
OUT=results/diag_kvm; mkdir -p "$OUT"
Q=$(pgrep -u qemu -f "qemu-system.*guest=$GUEST_NAME") || { echo "VM not running"; exit 1; }
DUR=$((2 + 30 + 2 * 81 + 20))          # cooldown/stress start + warmup + 2 runs + margin
sudo -v
echo "[$(date +%T)] perf kvm stat record on QEMU pid $Q for ${DUR}s"
sudo taskset -c 16,17 perf kvm --host stat record -k CLOCK_MONOTONIC -p "$Q" -o "$OUT/perf.data" -- sleep "$DUR" > "$OUT/perf_record.log" 2>&1 &
PERF=$!
echo "[$(date +%T)] turbostat SMI every 1 s for ${DUR}s"
sudo taskset -c 16,17 turbostat --quiet --cpu 16 --show Time_Of_Day_Seconds,SMI --interval 1 --num_iterations "$DUR" --out "$OUT/turbostat.txt" > "$OUT/turbostat_stderr.log" 2>&1 &
TSTAT=$!
sleep 3
python3 -c "import time; print(\"wall\", time.time(), \"mono\", time.monotonic())" > "$OUT/clock_ref.txt"
RUNS=2 GUEST_WRAP="taskset -c 1" ./scripts/measure_step.sh step3b diag_kvmexit "$STRESS_CPUS"
wait "$PERF" || true
wait "$TSTAT" || true
sudo chown "$(id -un):$(id -gn)" "$OUT/perf.data" "$OUT/turbostat.txt"
perf kvm --input "$OUT/perf.data" stat report --stdio --event=vmexit  > "$OUT/report_vmexit.txt" 2>&1 || true
perf kvm --input "$OUT/perf.data" stat report --stdio --event=ioport  > "$OUT/report_ioport.txt" 2>&1 || true
perf script -i "$OUT/perf.data" -F tid,cpu,time,event,trace > "$OUT/exits_script.txt" 2>/dev/null || true
echo "[$(date +%T)] done; reports in $OUT"
