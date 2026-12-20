"""Export jitter-limited SNR curves and a seeded small-jitter model check."""
from pathlib import Path
import argparse
import csv
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from analyze import save_figure

def make_theory(out):
    out = Path(out); out.mkdir(parents=True,exist_ok=True)
    frequency = np.geomspace(1, 10000, 400)
    fig, ax = plt.subplots(figsize=(10,6))
    rows = []
    for sigma in [1e-7,1e-6,1e-5,1e-4]:
        prediction = -20*np.log10(2*np.pi*frequency*sigma)
        valid = 2*np.pi*frequency*sigma < .1
        ax.semilogx(frequency[valid],prediction[valid],label=f'RMS jitter {sigma*1e6:g} us')
        ax.semilogx(frequency[~valid],prediction[~valid],ls=':',alpha=.4,color=ax.lines[-1].get_color())
        rows.extend(zip(frequency,np.full(len(frequency),sigma),prediction,valid))
    ax.axhline(6.02*10+1.76,color='black',ls='--',label='Ideal 10-bit full-scale quantization SNR')
    ax.set(xlabel='Input sine frequency (Hz)',ylabel='Jitter-only SNR prediction (dB)',
           title='THEORY ONLY | dotted portions violate 2*pi*f*sigma < 0.1')
    ax.legend(); ax.grid(True,which='both',alpha=.2)
    save_figure(fig,out,'snr_prediction')
    with (out/'snr_prediction.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['frequency_hz','sigma_s','jitter_only_snr_db','small_error_region']);w.writerows(rows)

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',default='examples/theory')
    make_theory(p.parse_args().out)
