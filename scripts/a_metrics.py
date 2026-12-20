#!/usr/bin/env python3
"""A-side extra metrics for one B_measurement_toolkit run (does not modify B's code or outputs).

Usage: python3 a_metrics.py RUN_DIR   -> writes RUN_DIR/analysis/a_metrics.json

1. Overrun events (from timestamps): an event starts at a sample with lateness >= T after a
   sample with lateness < T. Reports event count, deadlines missed per event, catch-up burst length.
2. Spectral spurs: same spectrum as B's analyze.py (Hann window, one-sided amplitude,
   dB relative to the largest bin). Tracks the spurs first seen at 213/287/463 Hz,
   plus any other peak clearly above the noise floor.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

TRACKED_HZ = [213.0, 287.0, 463.0]   # spurs seen in vm_smoke_10s (2026-12-07)
SEARCH_HZ = 3.0                      # search window +- around each tracked frequency
NEW_SPUR_MARGIN_DB = 15.0            # "other spurs": local peaks this far above the median floor
EXCLUDE_TONE_HZ = 2.0                # skip bins this close to the tone and its harmonics


def load(run):
    meta = json.loads((run / 'metadata.json').read_text(encoding='utf-8'))
    with (run / 'samples.csv').open(newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    target = np.array([int(r['target_time_ns']) for r in rows], dtype=np.int64)
    actual = np.array([int(r['actual_time_ns']) for r in rows], dtype=np.int64)
    value = np.array([float(r['value']) for r in rows])
    return meta, target, actual, value


def overruns(lateness, period):
    late = lateness >= period
    starts = np.flatnonzero(late & ~np.concatenate(([False], late[:-1])))
    events = []
    for s in starts:
        e = s
        while e + 1 < len(late) and late[e + 1]:
            e += 1
        events.append(dict(start_index=int(s), burst_len=int(e - s + 1),
                           max_lateness_us=float(lateness[s:e + 1].max() / 1000),
                           deadlines_missed=int(lateness[s:e + 1].max() // period)))
    return dict(
        overrun_event_count=len(events),
        overrun_sample_count=int(late.sum()),
        deadlines_missed_total=int(sum(ev['deadlines_missed'] for ev in events)),
        deadlines_missed_max=max((ev['deadlines_missed'] for ev in events), default=0),
        catchup_burst_len_max=max((ev['burst_len'] for ev in events), default=0),
        late_over_half_period_count=int(np.sum(lateness >= period / 2)),
        events_first_20=events[:20])


def spectrum(y, fs):
    # identical to B's analyze.py display spectrum
    window = np.hanning(len(y))
    amp = np.abs(np.fft.rfft((y - y.mean()) * window)) / window.sum()
    amp[1:] *= 2
    if len(y) % 2 == 0:
        amp[-1] /= 2
    db = 20 * np.log10(np.maximum(amp / max(float(amp.max()), np.finfo(float).tiny), 1e-15))
    return np.fft.rfftfreq(len(y), 1 / fs), db


def spurs(freq, db, tone, fs):
    floor = float(np.median(db[1:]))
    tracked = []
    for f0 in TRACKED_HZ:
        m = (freq >= f0 - SEARCH_HZ) & (freq <= f0 + SEARCH_HZ)
        i = np.flatnonzero(m)[np.argmax(db[m])]
        tracked.append(dict(nominal_hz=f0, peak_hz=float(freq[i]), peak_db=float(db[i]),
                            above_floor_db=float(db[i] - floor)))
    harmonics = [abs(((k * tone + fs / 2) % fs) - fs / 2) for k in range(1, 6)]
    keep = np.ones(len(freq), bool)
    keep[0] = False
    for h in harmonics:
        keep &= np.abs(freq - h) > EXCLUDE_TONE_HZ
    local_max = np.zeros(len(freq), bool)
    local_max[1:-1] = (db[1:-1] > db[:-2]) & (db[1:-1] >= db[2:])
    cand = np.flatnonzero(keep & local_max & (db > floor + NEW_SPUR_MARGIN_DB))
    cand = cand[np.argsort(db[cand])[::-1]][:10]
    others = [dict(hz=float(freq[i]), db=float(db[i]), above_floor_db=float(db[i] - floor))
              for i in sorted(cand)]
    return dict(noise_floor_median_db=floor, tracked_spurs=tracked, other_spurs_top10=others,
                method=f'Hann one-sided amplitude, dB re largest bin (same as analyze.py); '
                       f'tracked = max bin within +-{SEARCH_HZ} Hz; others = local maxima > floor+{NEW_SPUR_MARGIN_DB} dB, '
                       f'excluding +-{EXCLUDE_TONE_HZ} Hz around tone harmonics 1..5')


def main():
    run = Path(sys.argv[1])
    meta, target, actual, value = load(run)
    period = int(meta['period_ns'])
    fs, tone = 1e9 / period, float(meta['tone_hz'])
    out = dict(run=run.name, label=meta.get('label'), repeat=meta.get('repeat'),
               **overruns(actual - target, period),
               **spurs(*spectrum(value, fs), tone, fs))
    (run / 'analysis').mkdir(exist_ok=True)
    (run / 'analysis' / 'a_metrics.json').write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in out.items() if k not in ('events_first_20', 'other_spurs_top10')}, indent=2))


if __name__ == '__main__':
    main()
