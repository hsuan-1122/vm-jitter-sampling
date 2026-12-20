"""Seeded model data ONLY; does not measure this computer or a VM."""
import argparse
import numpy as np
from common import new_run, save_json, write_samples

def generate(out, sigma_us=20, seed=42, rate=1000, seconds=20, tone=37, label='MODEL_ONLY'):
    if not np.isfinite([sigma_us, rate, seconds, tone]).all() or sigma_us < 0 or rate <= 0 or seconds <= 0 or not 0 < tone < rate/2:
        raise ValueError('Invalid model parameters')
    n = int(rate * seconds)
    if not 32 <= n <= 20000000:
        raise ValueError('Require 32..20000000 samples')
    period = int(np.floor(1e9 / rate + .5))
    rng = np.random.default_rng(seed)
    target = np.arange(n, dtype=np.int64) * period
    # Shift by a constant so modeled lateness is nonnegative, without changing sigma.
    error = np.rint(rng.normal(0, sigma_us * 1000, n)).astype(np.int64)
    error -= min(0, int(error.min()))
    actual = target + error
    if np.any(np.diff(actual) <= 0):
        raise ValueError('Model reorders samples; reduce jitter relative to the period')
    value = np.sin(2 * np.pi * tone * actual * 1e-9)
    path, meta = new_run(out, mode='model', simulated=True, label=label,
        repeat=1, rate_hz=1e9 / period, period_ns=period, tone_hz=tone,
        model_sigma_us=sigma_us, seed=seed, seconds=seconds,
        timestamp_semantics='MODEL_ONLY_virtual_sine', overrun_policy='not_applicable')
    write_samples(path / 'samples.csv', zip(range(n), target, actual, actual, value))
    meta['status'] = 'complete'
    save_json(path / 'metadata.json', meta)
    return path

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True)
    p.add_argument('--sigma-us', type=float, default=20)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--rate', type=float, default=1000)
    p.add_argument('--seconds', type=float, default=20)
    p.add_argument('--tone', type=float, default=37)
    p.add_argument('--label', default='MODEL_ONLY')
    a = p.parse_args()
    generate(a.out, a.sigma_us, a.seed, a.rate, a.seconds, a.tone, a.label)
