#!/usr/bin/env python3
"""Collect every condition's summary.csv into two tables (stdlib only).

Usage: scripts/aggregate_summary.py            (scans results/step*/*/summary.csv)
Outputs:
  results/summary_by_condition.csv  one row per condition: median / min / max of each metric (n runs)
  results/runs_long.csv             one row per run x metric (step, condition, run, metric, value) -> box plots
"""
import csv
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / 'results'
METRICS = ['mean_us', 'jitter_rms_us', 'p99_us', 'max_us', 'snr_db', 'sndr_db', 'pred_snr_db',
           'overrun_events', 'overrun_samples', 'missed_max', 'spur213_db', 'spur287_db', 'spur463_db', 'floor_db',
           'snr_excl_overrun_db', 'excluded_pct']   # last two from snr_excl.csv (scripts/snr_excl_overrun.py)

long_rows, cond_rows = [], []
for f in sorted(ROOT.glob('step*/*/summary.csv')):
    step, cond = f.parent.parent.name, f.parent.name
    runs = list(csv.DictReader(f.open()))
    ex = f.parent / 'snr_excl.csv'
    if ex.exists():
        extra = {r['run']: r for r in csv.DictReader(ex.open())}
        for r in runs:
            r.update({k: extra.get(r['run'], {}).get(k, '') for k in ('snr_excl_overrun_db', 'excluded_pct')})
    row = dict(step=step, condition=cond, n_runs=len(runs))
    for m in METRICS:
        have = [r for r in runs if r.get(m) not in (None, '')]
        vals = [float(r[m]) for r in have]
        for r, v in zip(have, vals):
            long_rows.append(dict(step=step, condition=cond, run=r['run'], metric=m, value=v))
        if vals:
            row.update({f'{m}_median': round(st.median(vals), 3), f'{m}_min': round(min(vals), 3),
                        f'{m}_max': round(max(vals), 3)})
    cond_rows.append(row)

with (ROOT / 'summary_by_condition.csv').open('w', newline='') as fo:
    keys = ['step', 'condition', 'n_runs'] + [f'{m}_{s}' for m in METRICS for s in ('median', 'min', 'max')]
    w = csv.DictWriter(fo, fieldnames=keys)
    w.writeheader()
    w.writerows(cond_rows)
with (ROOT / 'runs_long.csv').open('w', newline='') as fo:
    w = csv.DictWriter(fo, fieldnames=['step', 'condition', 'run', 'metric', 'value'])
    w.writeheader()
    w.writerows(long_rows)

show = ['snr_db', 'snr_excl_overrun_db', 'jitter_rms_us', 'p99_us', 'overrun_events']
print(f"{'condition':28s} n " + ''.join(f'{m + " med [min, max]":>30s}' for m in show))
for r in cond_rows:
    print(f"{r['condition']:28s} {r['n_runs']} " + ''.join(
        f"{r[m + '_median']:>12.1f} [{r[m + '_min']:7.1f},{r[m + '_max']:7.1f}]" if m + '_median' in r else f"{'NA':>30s}" for m in show))
