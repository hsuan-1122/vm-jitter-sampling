"""Compare per-run summaries without pooling samples or assuming a shared backend."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from analyze import analyze, save_figure

def compare(paths, out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    metrics=[analyze(p) for p in paths]
    contract={(m['mode'],m['simulated'],m['period_ns'],m['tone_hz'],m['sample_count']) for m in metrics}
    if len(contract) != 1:
        raise ValueError('Do not combine different modes, model/real data, rates, tones or record lengths')
    fields=['label','repeat','mode','simulated','sample_count','centered_jitter_rms_us',
            'lateness_p99_us','max_lateness_us','wake_after_next_deadline_fraction',
            'sine_fit_snr_db','sine_fit_sndr_db']
    with (out/'comparison.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(metrics)
    groups=defaultdict(list)
    for m in metrics: groups[m['label']].append(m)
    fig,axes=plt.subplots(1,2,figsize=(12,5))
    for ax,key,ylabel in zip(axes,['centered_jitter_rms_us','sine_fit_sndr_db'],['Centered RMS jitter (us)','Sine-fit SNDR (dB)']):
        for i,(label,items) in enumerate(groups.items()):
            y=[m[key] for m in items if m[key] is not None]
            if y:
                offsets=np.linspace(-.07,.07,len(y)) if len(y)>1 else np.zeros(1)
                ax.scatter(i+offsets,y,alpha=.7)
                ax.plot([i-.2,i+.2],[np.median(y)]*2,color='black')
        ax.set_xticks(range(len(groups)),list(groups),rotation=25,ha='right');ax.set_ylabel(ylabel)
    fig.suptitle(('MODEL ONLY | ' if metrics[0]['simulated'] else '')+'Each dot = one run; black line = median')
    save_figure(fig,out,'comparison')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('runs',nargs='+');p.add_argument('--out',required=True)
    a=p.parse_args();compare(a.runs,a.out)
