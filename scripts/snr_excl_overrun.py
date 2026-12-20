#!/usr/bin/env -S /home/momo/vm-jitter-project/.venv/bin/python
"""SNR with the overrun (SMI) stalls removed, to show the effect of the software tuning alone.

Usage: scripts/snr_excl_overrun.py RESULT_DIR [RESULT_DIR ...]   (e.g. results/step4/step4a1_timerslack)
For every runs/<label>_r0*/samples.csv in RESULT_DIR:
  - an overrun event = a sample with lateness >= one period (T = 1 ms); the excluded region runs from
    PRE samples before it, through the catch-up burst (following samples while lateness >= 200 us),
    to POST samples after it
  - SNR is B's own metric (analyze.sine_metrics: known-frequency least squares on NOMINAL time,
    DC + harmonics 2..5 removed) evaluated once on all samples (must match B's snr_db) and once on
    the remaining samples only
Writes RESULT_DIR/snr_excl.csv: run, snr_all_db, snr_excl_overrun_db, excluded_samples, excluded_pct, events
"""
import csv, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'partB/extracted/B_measurement_toolkit'))
from analyze import sine_metrics   # B's metric, unchanged

PRE, POST, CATCHUP_NS = 2, 5, 200_000
for d in map(Path, sys.argv[1:]):
    rows = []
    for rd in sorted(d.glob('runs/*_r0*')):
        meta = json.loads((rd / 'metadata.json').read_text())
        a = np.loadtxt(rd / 'samples.csv', delimiter=',', skiprows=1)
        target, actual, y = a[:, 1], a[:, 2], a[:, 4]
        late = actual - target
        period = int(meta['period_ns']); fs = 1e9 / period
        tone = float(meta.get('tone_hz', meta.get('tone', 37)))
        keep = np.ones(len(y), bool); events = 0; i = 0
        while i < len(late):
            if late[i] >= period:
                events += 1; j = i
                while j + 1 < len(late) and late[j + 1] >= CATCHUP_NS:
                    j += 1
                keep[max(0, i - PRE):min(len(y), j + POST + 1)] = False
                i = j + 1
            else:
                i += 1
        t = target / 1e9
        all_db = sine_metrics(t, y, tone, fs)[0]['sine_fit_snr_db']
        ex_db = sine_metrics(t[keep], y[keep], tone, fs)[0]['sine_fit_snr_db']
        rows.append(dict(run=rd.name, snr_all_db=round(all_db, 3), snr_excl_overrun_db=round(ex_db, 3),
                         excluded_samples=int((~keep).sum()), excluded_pct=round(100 * (~keep).mean(), 4), events=events))
    if rows:
        with (d / 'snr_excl.csv').open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
        print(d.name, ' '.join(f"{r['run'][-3:]}:{r['snr_all_db']:.1f}->{r['snr_excl_overrun_db']:.1f}" for r in rows))
