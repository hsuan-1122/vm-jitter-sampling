#!/usr/bin/env -S /home/momo/vm-jitter-project/.venv/bin/python
"""Extra metrics for HARDWARE-mode runs (FT232H + MCP3008). Does not modify B's code or outputs.

Usage: scripts/hw_metrics.py RESULT_DIR [RESULT_DIR ...]  -> RESULT_DIR/hw_metrics.csv

Per run:
  f_est_hz          tone frequency estimated from the data (least squares on NOMINAL time, fine search
                    around the metadata tone); the generator dial is not exact, and B's SNR assumes it is
  snr_b_db          B's metric as is (known tone from metadata, nominal time)
  snr_fest_db       B's metric (sine_snr: same fit, alias-safe merging) with tone = f_est, nominal time
  snr_fest_mid_db   same, but on the measured time (midpoint of the read bracket) = what the samples
                    would give if the timing error were known; ~ ADC + generator ceiling
  snr_excl_db       snr_fest_db with the overrun (SMI) regions removed (same rule as snr_excl_overrun.py)
  late_*            wake-up lateness (same as software mode)
  read_*            USB round trip of one SPI exchange (read_end - actual): the passthrough path cost
  ap_jit_*          aperture-time proxy error: midpoint - target (wake lateness + half the USB round trip)
  snr_blk_db        10 s blocks, tone re-fitted per block, overrun regions removed, nominal time, median of
                    blocks: removes slow generator drift and the stalls, keeps the fast timing jitter
  snr_blk_mid_db    same on the measured time (bracket midpoint): ~ ceiling of ADC + generator + USB-phase noise
  ap_sigma_us       std of (midpoint - target) outside the overrun regions = fast aperture-time jitter proxy
  pred_ap_snr_db    -20 log10(2 pi f sigma): SNR if that jitter were the only noise
  stall16_count     USB exchanges longer than 8 ms (FTDI latency timer, 16 ms default)
  late_sigma_us     std of the wake lateness outside the overrun regions (sigma_t of THEORY.md)
  snr_s02_db        0.2 s blocks (tone, phase, DC re-fitted per block), overrun regions removed, median of blocks.
                    At 400 Hz the generator-vs-computer clock wanders by tens of us over seconds (ppm-level
                    relative drift); short blocks remove that slow wander and keep the fast scheduling jitter
  late_sigma_s02_us / ap_sigma_s02_us   sigma of wake lateness / bracket midpoint after removing a linear trend
                    in every 0.2 s block (same time scale as snr_s02_db); pred_*_s02_db = -20 log10(2 pi f sigma)
  pred_late_snr_db  -20 log10(2 pi f sigma_t) with sigma_t = late_sigma_us
"""
import csv, json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'partB/extracted/B_measurement_toolkit'))
from analyze import sine_metrics   # B's metric, unchanged

PRE, POST, CATCHUP_NS = 2, 5, 200_000


def sine_snr(t, y, tone, fs):
    """B's metric (least squares on the given time, SNR = fundamental / residual after DC + harmonics 2..5),
    but aliased harmonics closer than 1/(2 T) to one already in the model are merged (T = record length).
    B's sine_metrics merges only within fs*1e-10: at 400 Hz / 1 kHz an estimated tone such as 399.9996 Hz
    then adds near-duplicate columns (199.9988 + 200.0008, 399.9996 + 400.0016, 0.002 Hz next to DC) that
    absorb amplitude/phase wander in short blocks and inflate the SNR. Identical to B where nothing aliases."""
    T = t[-1] - t[0]; tol = 0.5 / T if T > 0 else 0
    used = [0.0]; cols = [np.ones(len(t))]
    for h in range(1, 6):
        f = abs(((h * tone + fs / 2) % fs) - fs / 2)
        if any(abs(f - u) < max(tol, fs * 1e-10) for u in used) or abs(f - fs / 2) < max(tol, fs * 1e-10):
            if h == 1: raise ValueError('tone too close to DC or Nyquist')
            continue
        used.append(f); cols += [np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t)]
    X = np.column_stack(cols); c = np.linalg.lstsq(X, y, rcond=None)[0]
    r = y - X @ c; fund = X[:, 1:3] @ c[1:3]
    return float(10 * np.log10(np.mean(fund ** 2) / np.mean(r ** 2)))


def fit_resid(t, y, f):
    X = np.column_stack([np.ones_like(t), np.sin(2 * np.pi * f * t), np.cos(2 * np.pi * f * t)])
    r = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    return float(r @ r)


def estimate_f(t, y, f0):
    # coarse FFT peak (zero padded) in [0.8 f0, 1.2 f0], then golden-section refine of the 1-tone fit
    n = len(y); fs = 1 / (t[1] - t[0])
    F = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(n), 8 * n)); fr = np.fft.rfftfreq(8 * n, 1 / fs)
    m = (fr > 0.8 * f0) & (fr < 1.2 * f0)
    fc = fr[m][np.argmax(F[m])]; d = fs / (8 * n)
    a, b = fc - 2 * d, fc + 2 * d; g = (5 ** .5 - 1) / 2
    for _ in range(60):
        c1, c2 = b - g * (b - a), a + g * (b - a)
        if fit_resid(t, y, c1) < fit_resid(t, y, c2): b = c2
        else: a = c1
    return (a + b) / 2


def keep_mask(late, period):
    keep = np.ones(len(late), bool); events = 0; i = 0
    while i < len(late):
        if late[i] >= period:
            events += 1; j = i
            while j + 1 < len(late) and late[j + 1] >= CATCHUP_NS: j += 1
            keep[max(0, i - PRE):j + POST + 1] = False; i = j + 1
        else: i += 1
    return keep, events


def pct(x, q): return float(np.percentile(x, q))


for d in map(Path, sys.argv[1:]):
    rows = []
    for rd in sorted(d.glob('runs/*_r0*')):
        if not (rd / 'samples.csv').exists(): continue
        meta = json.loads((rd / 'metadata.json').read_text())
        if meta.get('mode') != 'hardware': continue
        a = np.loadtxt(rd / 'samples.csv', delimiter=',', skiprows=1)
        target, actual, end, y = a[:, 1], a[:, 2], a[:, 3], a[:, 4]
        period = int(meta['period_ns']); fs = 1e9 / period; tone = float(meta['tone_hz'])
        t = target * 1e-9; mid = (actual + end) / 2
        f = estimate_f(t, y, tone)
        late = actual - target; rd_ns = end - actual; ap = mid - target
        keep, events = keep_mask(late, period)
        snr = lambda tt, yy, ff: sine_snr(tt, yy, ff, fs)
        rows.append(dict(run=rd.name, f_set_hz=tone, f_est_hz=round(f, 5),
            snr_b_db=sine_metrics(t, y, tone, fs)[0]['sine_fit_snr_db'], snr_fest_db=snr(t, y, f), snr_fest_mid_db=snr(mid * 1e-9, y, f),
            snr_excl_db=snr(t[keep], y[keep], f), excluded_pct=100 * (1 - keep.mean()), overrun_events=events,
            late_p50_us=pct(late, 50) / 1e3, late_p99_us=pct(late, 99) / 1e3, late_p999_us=pct(late, 99.9) / 1e3,
            late_max_us=late.max() / 1e3, jitter_rms_us=float(np.std(late)) / 1e3,
            read_p50_us=pct(rd_ns, 50) / 1e3, read_p99_us=pct(rd_ns, 99) / 1e3, read_p999_us=pct(rd_ns, 99.9) / 1e3,
            read_max_us=rd_ns.max() / 1e3, read_std_us=float(np.std(rd_ns)) / 1e3,
            ap_jit_rms_us=float(np.std(ap)) / 1e3, ap_p99_us=pct(ap, 99) / 1e3,
            rail_fraction=float(np.mean((y <= 0) | (y >= 1023))), code_min=int(y.min()), code_max=int(y.max())))
        blk, blkm = [], []
        B = min(int(10 * fs), len(y))   # short probes: one block
        for k in range(0, len(y) - B + 1, B):
            sl = slice(k, k + B); m = keep[sl]
            tb, yb, mb = t[sl][m], y[sl][m], mid[sl][m] * 1e-9
            fb = estimate_f(t[sl], y[sl], f)
            blk.append(snr(tb, yb, fb)); blkm.append(snr(mb, yb, fb))
        apk = ap[keep]
        sig = float(np.std(apk)) * 1e-9
        rows[-1].update(snr_blk_db=float(np.median(blk)), snr_blk_mid_db=float(np.median(blkm)),
            ap_sigma_us=sig * 1e6, pred_ap_snr_db=float(-20 * np.log10(2 * np.pi * f * sig)),
            stall16_count=int(np.sum(rd_ns > 8e6)))
        ls = float(np.std(late[keep])) * 1e-9
        rows[-1].update(late_sigma_us=ls * 1e6, pred_late_snr_db=float(-20 * np.log10(2 * np.pi * f * ls)))
        S = int(0.2 * fs); v02 = []; dl, da = [], []
        for k in range(0, len(y) - S + 1, S):
            m = keep[k:k + S]
            if m.sum() < 0.8 * S: continue
            tb = t[k:k + S][m]
            v02.append(snr(tb, y[k:k + S][m], f))
            for arr, acc in ((late, dl), (ap, da)):
                z = arr[k:k + S][m]; acc.append(z - np.polyval(np.polyfit(tb, z, 1), tb))
        sl, sa = float(np.std(np.concatenate(dl))) * 1e-9, float(np.std(np.concatenate(da))) * 1e-9
        rows[-1].update(snr_s02_db=float(np.median(v02)), late_sigma_s02_us=sl * 1e6, ap_sigma_s02_us=sa * 1e6,
            pred_late_s02_db=float(-20 * np.log10(2 * np.pi * f * sl)), pred_ap_s02_db=float(-20 * np.log10(2 * np.pi * f * sa)))
    if not rows:
        print(f'{d}: no hardware runs'); continue
    with open(d / 'hw_metrics.csv', 'w', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for r in rows:
        print(' '.join(f'{k}={v:.2f}' if isinstance(v, float) else f'{k}={v}' for k, v in r.items()))
