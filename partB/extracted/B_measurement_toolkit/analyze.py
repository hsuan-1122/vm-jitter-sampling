"""Validate a run, compute timing/sine-fit metrics, and export PNG/SVG figures."""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from common import FIELDS, save_json

def db_ratio(signal, noise):
    if signal <= 0 or noise <= 0:
        return None  # JSON null rather than nonstandard Infinity
    return float(10 * np.log10(signal / noise))

def timing_metrics(target, actual, end):
    period = int(target[1] - target[0])
    error = (actual - target).astype(float)
    interval_error = np.diff(actual).astype(float) - period
    centered = error - error.mean()
    return dict(sample_count=len(target), period_ns=period,
        mean_lateness_us=float(error.mean()/1000),
        lateness_rms_us=float(np.sqrt(np.mean(error**2))/1000),
        centered_jitter_rms_us=float(np.sqrt(np.mean(centered**2))/1000),
        lateness_p50_us=float(np.percentile(error, 50)/1000),
        lateness_p95_us=float(np.percentile(error, 95)/1000),
        lateness_p99_us=float(np.percentile(error, 99)/1000),
        max_lateness_us=float(error.max()/1000), min_lateness_us=float(error.min()/1000),
        interval_error_rms_us=float(np.sqrt(np.mean(interval_error**2))/1000),
        wake_after_next_deadline_count=int(np.sum(error >= period)),
        wake_after_next_deadline_fraction=float(np.mean(error >= period)),
        read_finished_after_next_deadline_fraction=float(np.mean(end - target >= period)),
        read_duration_mean_us=float(np.mean(end-actual)/1000),
        read_duration_p99_us=float(np.percentile(end-actual, 99)/1000),
        effective_rate_hz=float((len(actual)-1)*1e9/(int(actual[-1])-int(actual[0]))))

def sine_metrics(t, y, tone, fs):
    # Fit on NOMINAL time so a timing-aware fit cannot hide sampling errors.
    columns = [np.ones(len(t))]
    used = []
    for harmonic in range(1, 6):
        f = abs(((harmonic * tone + fs/2) % fs) - fs/2)
        if f < fs * 1e-10 or abs(f-fs/2) < fs*1e-10:
            continue
        if any(abs(f-old) < fs*1e-10 for old in used):
            continue
        used.append(f)
        columns.extend([np.sin(2*np.pi*f*t), np.cos(2*np.pi*f*t)])
    design = np.column_stack(columns)
    coeff, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    if rank != design.shape[1] or len(y) <= design.shape[1]:
        raise ValueError('Sine-fit design is rank deficient; use a longer record or a different tone')
    fundamental = design[:, 1:3] @ coeff[1:3]
    residual_all = y - design @ coeff
    residual_fund = y - coeff[0] - fundamental
    signal_power = float(np.mean(fundamental**2))
    return dict(sine_fit_snr_db=db_ratio(signal_power, np.mean(residual_all**2)),
        sine_fit_sndr_db=db_ratio(signal_power, np.mean(residual_fund**2)),
        fitted_peak_amplitude=float(np.hypot(*coeff[1:3])), fitted_dc=float(coeff[0]),
        fitted_aliased_harmonic_frequencies_hz=used,
        metric_method='Known-frequency nominal-time least squares; SNR removes DC and harmonics 2..5; SNDR removes DC and fundamental only'), fundamental + coeff[0]

def load_run(path):
    path = Path(path)
    meta = json.loads((path/'metadata.json').read_text(encoding='utf-8'))
    if meta.get('schema_version') != 1 or meta.get('status') != 'complete':
        raise ValueError('Require schema_version 1 and a complete run')
    with (path/'samples.csv').open(newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError(f'CSV header must be {FIELDS}')
        rows = [(int(r[FIELDS[0]]), int(r[FIELDS[1]]), int(r[FIELDS[2]]),
                 int(r[FIELDS[3]]), float(r[FIELDS[4]])) for r in reader]
    if len(rows) < 32:
        raise ValueError('At least 32 samples required')
    idx, target, actual, end = [np.array([r[k] for r in rows], dtype=np.int64) for k in range(4)]
    value = np.array([r[4] for r in rows])
    if not np.isfinite(value).all() or not np.array_equal(idx, np.arange(len(rows))):
        raise ValueError('Nonfinite values or missing/duplicate/out-of-order sample indices')
    if target[0] != 0 or not np.all(np.diff(target) == meta['period_ns']) or meta['period_ns'] <= 0:
        raise ValueError('Targets must start at zero and have the metadata period')
    if np.any(np.diff(actual) <= 0) or np.any(actual < target) or np.any(end < actual):
        raise ValueError('Nonmonotonic times, early wakeup, or invalid read brackets')
    return meta, target, actual, end, value

def save_figure(fig, out, name):
    fig.tight_layout()
    for ext in ['png', 'svg']:
        fig.savefig(Path(out)/f'{name}.{ext}', dpi=160)
    plt.close(fig)

def analyze(path):
    path = Path(path)
    meta, target, actual, end, y = load_run(path)
    fs, tone = 1e9/meta['period_ns'], float(meta['tone_hz'])
    if not math.isfinite(tone) or not 0 < tone < fs/2:
        raise ValueError('Tone must lie strictly between DC and Nyquist')
    t = target.astype(float)*1e-9
    metrics = timing_metrics(target, actual, end)
    spectral, fit = sine_metrics(t, y, tone, fs)
    metrics.update(spectral)
    sigma = metrics['centered_jitter_rms_us']*1e-6
    metrics.update(label=meta['label'], repeat=meta.get('repeat', 1), mode=meta['mode'],
                   simulated=meta.get('simulated', False),
                   timestamp_semantics=meta['timestamp_semantics'],
                   tone_hz=tone, duration_s=float(len(t)/fs),
                   small_error_parameter=2*np.pi*tone*sigma,
                   timing_proxy_snr_prediction_db=(-20*math.log10(2*math.pi*tone*sigma) if sigma > 0 else None))
    warnings = []
    if meta.get('simulated'):
        warnings.append('MODEL ONLY: not experimental evidence of virtualization improvements')
    if meta['mode'] == 'software':
        warnings.append('Values are a virtual sine evaluated at software wakeup times, not acquired ADC samples')
    if meta['mode'] == 'hardware':
        warnings.append('Host call timestamps are not ADC aperture timestamps; prediction is only a scheduling proxy')
        metrics['rail_code_fraction'] = float(np.mean((y <= 0) | (y >= 1023)))
        if metrics['rail_code_fraction']:
            warnings.append('Rail codes observed: check clipping, wiring and amplitude')
    if metrics['small_error_parameter'] >= .1:
        warnings.append('Small-jitter linearization may be inaccurate: 2*pi*f*sigma >= 0.1')
    if metrics['wake_after_next_deadline_count']:
        warnings.append('Catch-up samples present: late samples retained, not dropped or interpolated')
    if len(t)/fs*tone < 10:
        warnings.append('Fewer than 10 tone cycles: use a longer record')
    warnings.append('Sine-fit metrics assume accurately known fixed tone; drift, frequency mismatch and higher harmonics enter residual noise')
    metrics['warnings'] = warnings
    out = path/'analysis'
    out.mkdir(exist_ok=True)
    save_json(out/'summary.json', metrics)
    title = ('MODEL ONLY | ' if meta.get('simulated') else '') + meta['label']
    error_us = (actual-target)/1000
    fig, axes = plt.subplots(2, 2, figsize=(12, 7))
    step = max(1, len(t)//15000)
    axes[0,0].plot(t[::step], error_us[::step], lw=.6)
    axes[0,0].set(xlabel='Nominal time (s)', ylabel='Lateness (us)')
    axes[0,1].hist(error_us, bins=80)
    axes[0,1].set(xlabel='Lateness (us)', ylabel='Count')
    sorted_error = np.sort(error_us)
    axes[1,0].plot(sorted_error, np.arange(1,len(t)+1)/len(t))
    axes[1,0].set(xlabel='Lateness (us)', ylabel='Empirical CDF')
    axes[1,1].plot(t[1::step], (np.diff(actual)-meta['period_ns'])[::step]/1000, lw=.6)
    axes[1,1].set(xlabel='Nominal time (s)', ylabel='Interval error (us)')
    fig.suptitle(title+' | Timing')
    save_figure(fig,out,'timing')
    fig, axes = plt.subplots(2,1,figsize=(11,7))
    stop = min(len(t), max(100, int(5*fs/tone)))
    axes[0].plot(t[:stop], y[:stop], '.-', ms=2, label='Values on nominal grid')
    axes[0].plot(t[:stop], fit[:stop], label='Fitted fundamental')
    axes[0].set(xlabel='Nominal time (s)',ylabel='Value'); axes[0].legend()
    # One-sided amplitude spectrum; Hann coherent gain correction, DC/Nyquist not doubled.
    window = np.hanning(len(y))
    amplitude = np.abs(np.fft.rfft((y-y.mean())*window))/window.sum()
    amplitude[1:] *= 2
    if len(y)%2 == 0:
        amplitude[-1] /= 2
    reference = max(float(amplitude.max()),np.finfo(float).tiny)
    axes[1].plot(np.fft.rfftfreq(len(y),1/fs),20*np.log10(np.maximum(amplitude/reference,1e-15)),lw=.7)
    axes[1].set(xlabel='Frequency on nominal grid (Hz)',ylabel='Amplitude (dB re largest bin)',ylim=(-140,5))
    fig.suptitle(title+' | Hann FFT (display only; metrics use sine fit)')
    save_figure(fig,out,'signal_fft')
    return metrics

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run')
    a = p.parse_args()
    print(json.dumps(analyze(a.run),indent=2,ensure_ascii=False,allow_nan=False))
