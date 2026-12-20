#!/usr/bin/env python3
"""Build OUT/summary.csv from OUT/runs/LABEL_r0*/analysis/{summary,a_metrics}.json.
Usage: scripts/summarize_label.py OUT LABEL"""
import csv, json, sys, glob, os
out, label = sys.argv[1], sys.argv[2]
rows = []
for d in sorted(glob.glob(f'{out}/runs/{label}_r0*')):
    s = json.load(open(f'{d}/analysis/summary.json')); a = json.load(open(f'{d}/analysis/a_metrics.json'))
    row = dict(run=os.path.basename(d), mean_us=s['mean_lateness_us'], jitter_rms_us=s['centered_jitter_rms_us'],
               p99_us=s['lateness_p99_us'], max_us=s['max_lateness_us'], snr_db=s['sine_fit_snr_db'],
               sndr_db=s['sine_fit_sndr_db'], pred_snr_db=s['timing_proxy_snr_prediction_db'],
               overrun_events=a['overrun_event_count'], overrun_samples=a['overrun_sample_count'],
               missed_max=a['deadlines_missed_max'], floor_db=a['noise_floor_median_db'])
    for t in a['tracked_spurs']:
        row[f"spur{int(t['nominal_hz'])}_db"] = t['peak_db']
    row['other_spurs'] = ' '.join(f"{o['hz']:.0f}Hz:{o['db']:.1f}" for o in a['other_spurs_top10'])
    rows.append(row)
with open(f'{out}/summary.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows:
    print(' | '.join(f'{k}={v:.2f}' if isinstance(v, float) else f'{k}={v}' for k, v in r.items()))
