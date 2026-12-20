#!/usr/bin/env -S /home/momo/vm-jitter-project/.venv/bin/python
"""37 Hz vs 400 Hz hardware SNR (0.2 s blocks, overruns excluded) per condition, with the jitter-only
theory prediction -20 log10(2 pi f sigma_t) and the 10-bit quantization ceiling.
Data: results/hw/<cond>/hw_metrics.csv (snr_s02_db, pred_late_s02_db).  Output: results/figures/hw_snr_37_vs_400.png"""
import csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parent.parent
font_manager.fontManager.addfont('/usr/share/fonts/google-droid-sans-fonts/DroidSansFallbackFull.ttf')
plt.rcParams.update({'font.family': ['DejaVu Sans', 'Droid Sans Fallback'], 'font.size': 11,
                     'axes.spines.top': False, 'axes.spines.right': False})
TEXT, TEXT2, GRID = '#1f1f1f', '#6b6b6b', '#e6e6e6'
C37, C400 = '#257de0', '#f47230'          # categorical slots 1, 2 (reference palette, light mode)
CONDS = [('native', 'native（host）'), ('hw_best', 'VM 最佳設定'), ('hw_step0', 'VM Step 0')]
FREQS = [('', '37 Hz', C37, -0.17), ('_400hz', '400 Hz', C400, 0.17)]
CEIL = {'37 Hz': 57.6, '400 Hz': 57.2}     # 10-bit quantization SNR for the measured amplitude

def load(name):
    d = name.replace('native', 'native_hw', 1) if name.startswith('native') else name
    return list(csv.DictReader(open(ROOT / 'results/hw' / d / 'hw_metrics.csv')))

fig, ax = plt.subplots(figsize=(10, 6.2))
ax.grid(axis='y', color=GRID, lw=0.8); ax.set_axisbelow(True)
rng = np.random.default_rng(1)
for i, (key, label) in enumerate(CONDS):
    for sfx, fl, col, dx in FREQS:
        rows = load(key + sfx)
        v = np.array([float(r['snr_s02_db']) for r in rows]); p = np.median([float(r['pred_late_s02_db']) for r in rows])
        x = i + dx
        ax.scatter(x + rng.uniform(-0.04, 0.04, len(v)), v, s=36, color=col, alpha=0.55, edgecolor='white', lw=1, zorder=3)
        m = np.median(v)
        ax.plot([x - 0.11, x + 0.11], [m, m], color=col, lw=3, solid_capstyle='round', zorder=4)
        ax.scatter([x], [p], s=70, marker='D', facecolor='white', edgecolor=col, lw=2, zorder=5)
        ax.text(x + 0.13, m, f'{m:.1f}', va='center', ha='left', fontsize=10, color=TEXT)
ax.axhline(57.4, color=TEXT2, lw=1.2, ls=(0, (5, 4)), zorder=1)
ax.text(2.55, 57.9, '10-bit ADC 量化上限 ≈ 57 dB', ha='right', va='bottom', fontsize=9.5, color=TEXT2)
ax.set_xticks(range(len(CONDS)), [c[1] for c in CONDS], fontsize=11)
ax.set_xlim(-0.5, 2.6); ax.set_ylim(30, 66)
ax.set_ylabel('SNR (dB)', color=TEXT)
ax.tick_params(colors=TEXT2)
ax.set_title('37 Hz 時 SNR 被 ADC 上限蓋住；400 Hz 時 SNR 反映抖動', loc='left', color=TEXT, fontsize=13.5, pad=26)
ax.text(0, 1.025, '硬體模式（FT232H + MCP3008，1 kHz），每點一次 60 s run；SNR 以 0.2 s 分段、排除 SMI/overrun',
        transform=ax.transAxes, fontsize=9.5, color=TEXT2)
handles = [Line2D([], [], color=C37, lw=3, label='37 Hz（中位數）'), Line2D([], [], color=C400, lw=3, label='400 Hz（中位數）'),
           Line2D([], [], ls='', marker='o', color=TEXT2, alpha=0.55, ms=6, label='單次 run'),
           Line2D([], [], ls='', marker='D', mfc='white', mec=TEXT2, mew=2, ms=7, label='理論預測 −20·log₁₀(2πfσₜ)')]
ax.legend(handles=handles, loc='upper right', frameon=False, fontsize=9.5, ncol=2)
fig.text(0.01, 0.01, '理論預測只考慮抖動（σₜ = 喚醒延遲在 0.2 s 段內去趨勢後的標準差）。37 Hz 的預測接近或高於 ADC 上限（實測上限約 55 dB），各條件差異被上限蓋住。',
         fontsize=8.5, color=TEXT2)
fig.tight_layout(rect=(0, 0.03, 1, 1))
out = ROOT / 'results/figures/hw_snr_37_vs_400.png'
fig.savefig(out, dpi=180); print(out)
