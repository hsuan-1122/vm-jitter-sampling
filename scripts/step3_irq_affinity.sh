#!/usr/bin/env bash
# Step 3 (host, after reboot): move every device IRQ that can be moved to the housekeeping CPUs.
#   apply   save current affinities, set smp_affinity_list = HOST_CPUS for all IRQs, report the ones that refuse
#   revert  restore the affinities saved by the last apply
#   status  list IRQs whose effective affinity touches the RT cores
# Needs sudo for apply/revert. irqbalance must be off (scripts/step3_host_isolation.sh apply).
set -euo pipefail
cd "$(dirname "$0")/.."
. configs/cpu_layout.env
SAVE=configs/backup/irq_affinity_before_step3.txt
mkdir -p configs/backup

touches_rt(){ python3 - "$1" "$RT_CORES" <<'PY'
import sys
def expand(s):
    out = set()
    for part in s.split(','):
        if part.strip():
            a, _, b = part.partition('-'); out.update(range(int(a), int(b or a) + 1))
    return out
print('yes' if expand(sys.argv[1]) & expand(sys.argv[2]) else 'no')
PY
}

case "${1:-status}" in
  apply)
    [ "$(systemctl is-active irqbalance)" = "active" ] && { echo "irqbalance is running; stop it first"; exit 1; }
    # keep the first backup (taken before Step 3 was ever applied); later applies (after reboots) get a stamped copy
    [ -s "$SAVE" ] && SAVE_NOW="$SAVE.$(date +%Y%m%d_%H%M%S)" || SAVE_NOW="$SAVE"
    : > "$SAVE_NOW"
    for d in /proc/irq/[0-9]*; do echo "$(basename $d) $(cat $d/smp_affinity_list)" >> "$SAVE_NOW"; done
    ok=0; fail=0
    for d in /proc/irq/[0-9]*; do
      if echo "$HOST_CPUS" | sudo tee "$d/smp_affinity_list" >/dev/null 2>&1; then ok=$((ok+1)); else fail=$((fail+1)); echo "  cannot move irq$(basename $d) ($(ls $d | grep -vE 'affinity|node|spurious|smp' | tr '\n' ' '))"; fi
    done
    echo "moved=$ok refused=$fail (saved previous affinities to $SAVE_NOW)"
    "$0" status ;;
  revert)
    [ -f "$SAVE" ] || { echo "no $SAVE"; exit 1; }
    while read -r n aff; do echo "$aff" | sudo tee "/proc/irq/$n/smp_affinity_list" >/dev/null 2>&1 || echo "  irq$n: could not restore $aff"; done < "$SAVE"
    echo "restored from $SAVE" ;;
  status)
    n=0
    for d in /proc/irq/[0-9]*; do
      e=$(cat $d/effective_affinity_list 2>/dev/null || true); [ -z "$e" ] && continue
      if [ "$(touches_rt "$e")" = yes ]; then n=$((n+1)); echo "  irq$(basename $d) eff=$e $(ls $d | grep -vE 'affinity|node|spurious|smp' | tr '\n' ' ')"; fi
    done
    echo "IRQs with effective affinity on RT cores ($RT_CORES): $n" ;;
  *) echo "usage: $0 apply|revert|status"; exit 2 ;;
esac
