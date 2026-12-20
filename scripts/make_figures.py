#!/usr/bin/env -S /home/momo/vm-jitter-project/.venv/bin/python
"""Slide figures from results/runs_long.csv (run scripts/aggregate_summary.py first).

Outputs (PNG, 200 dpi) in results/figures/:
  steps_snr.png              SNR per step (box + every run)
  steps_snr_excl.png         SNR with overrun (SMI) samples removed
  steps_p99.png              p99 wake-up latency
  steps_overruns.png         overrun events per minute
  steps_overview.png         the four above as 2x2 small multiples
  steps_spurs.png            213 / 287 / 463 Hz spur level per step (median, min-max range)
Each step box holds the runs of that condition (Step 0 and Step 1: both rounds, 10 runs).
3b-2 is drawn in gray: a measured negative result that is NOT on the cumulative path.
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'results' / 'figures'
OUT.mkdir(parents=True, exist_ok=True)

# fonts: CJK sans so Chinese labels render
# static CJK font (the system Noto CJK is a variable font that matplotlib renders at its thinnest weight)
font_manager.fontManager.addfont('/usr/share/fonts/google-droid-sans-fonts/DroidSansFallbackFull.ttf')
plt.rcParams.update({'font.family': ['DejaVu Sans', 'Droid Sans Fallback'], 'font.size': 11,
                     'axes.edgecolor': '#999999', 'axes.labelcolor': '#191919', 'xtick.color': '#666666',
                     'ytick.color': '#666666', 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'axes.grid.axis': 'y', 'grid.color': '#e6e6e6', 'grid.linewidth': 0.8,
                     'axes.axisbelow': True})
TEXT, TEXT2, SURFACE = '#191919', '#666666', '#ffffff'
MAIN, OFFPATH = '#257de0', '#9c9c9c'                   # categorical slot 1; neutral gray for 3b-2
SPUR_COLORS = {'213': '#257de0', '287': '#f47230', '463': '#00b894'}   # categorical slots 1-3, fixed order

STEPS = [  # (x label, conditions, on the cumulative path)
    ('0\n基準', ['step0_baseline', 'step0_baseline_round2'], True),
    ('1\nvCPU pin', ['step1_vcpupin', 'step1_vcpupin_round2'], True),
    ('2\nemulator', ['step2_emulatorpin_round2'], True),
    ('3\nhost 隔離', ['step3_isolation'], True),
    ('3b-1\nguest taskset', ['step3b1_guest_taskset'], True),
    ('3b-2\nguest nohz', ['step3b2_guest_isolation'], False),
    ('4a-1\nslack 1ns', ['step4a1_timerslack'], True),
    ('4a-2\nguest FIFO', ['step4a2_guest_fifo'], True),
    ('4b\nvCPU FIFO', ['step4b_vcpu_fifo'], True),
    ('5a\npreempt=full', ['step5a_preempt_full'], True),
    ('5b\nguest RT', ['step5b_guest_rt'], True),
    ('6\nC-state/頻率', ['step6_cstate_freq'], True),
]

rows = list(csv.DictReader((ROOT / 'results' / 'runs_long.csv').open()))
present = {r['condition'] for r in rows}
STEPS = [s for s in STEPS if all(c in present for c in s[1])]


def values(conds, metric):
    return [float(r['value']) for r in rows if r['condition'] in conds and r['metric'] == metric]


def box_panel(ax, metric, title, unit, short=False):
    data = [values(c, metric) for _, c, _ in STEPS]
    xs = range(1, len(STEPS) + 1)
    bp = ax.boxplot(data, positions=list(xs), widths=0.5, patch_artist=True, showfliers=False,
                    medianprops=dict(color=TEXT, linewidth=2), whiskerprops=dict(color=TEXT2, linewidth=1),
                    capprops=dict(color=TEXT2, linewidth=1))
    for patch, (_, _, on) in zip(bp['boxes'], STEPS):
        c = MAIN if on else OFFPATH
        patch.set(facecolor=c + '33', edgecolor=c, linewidth=1.5)
    for x, d, (_, _, on) in zip(xs, data, STEPS):      # every run as a dot (n = 5 or 10)
        jitter = [(i - (len(d) - 1) / 2) * 0.05 for i in range(len(d))]
        ax.scatter([x + j for j in jitter], d, s=22, color=MAIN if on else OFFPATH,
                   edgecolor=SURFACE, linewidth=0.8, zorder=3)
    ax.set_xticks(list(xs), [s[0].split('\n')[0] if short else s[0] for s in STEPS], fontsize=10 if short else 9)
    nat = values(['native_baseline'], metric)       # native host reference (same sampler, no VM)
    if nat:
        m = sorted(nat)[len(nat) // 2]
        ax.axhline(m, color=TEXT2, linestyle=(0, (5, 3)), linewidth=1.5, zorder=1)
        ax.text(len(STEPS) + 0.45, m, f'Native\n{m:.1f}', va='center', ha='left', fontsize=9, color=TEXT2)
        ax.set_xlim(0.4, len(STEPS) + 1.1)
    ax.set_title(title, loc='left', color=TEXT, fontsize=13)
    ax.set_ylabel(unit, color=TEXT2)
    return ax


PANELS = [('snr_db', 'SNR（全部樣本）', 'dB', 'steps_snr.png'),
          ('snr_excl_overrun_db', 'SNR（排除 overrun 樣本；Step 3 起 overrun = SMI）', 'dB', 'steps_snr_excl.png'),
          ('p99_us', '喚醒延遲 p99', 'µs', 'steps_p99.png'),
          ('overrun_events', '每分鐘 overrun 次數', '次／分鐘', 'steps_overruns.png')]
NOTE = '0 基準｜1 vCPU pin｜2 emulator pin｜3 host 隔離｜3b-1 guest taskset｜3b-2 guest nohz_full｜4a-1 timer slack｜4a-2 guest FIFO｜4b vCPU FIFO｜5a preempt=full｜5b guest RT｜6 C-state/頻率\n虛線 = Native（host 直接執行，CPU 7，FIFO 80，slack 1 ns，同樣 stress）5 次中位數；每個箱形 = 該步驟所有 run（Step 0、1 各 10 次，其餘 5 次）；點 = 每次 run；灰色 3b-2 = 反效果，未納入累加'

for metric, title, unit, fname in PANELS:
    fig, ax = plt.subplots(figsize=(12, 4.6))
    box_panel(ax, metric, title, unit)
    fig.text(0.01, 0.01, NOTE, fontsize=8.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(OUT / fname, dpi=200, facecolor=SURFACE)
    plt.close(fig)

fig, axes = plt.subplots(2, 2, figsize=(16, 9))
for ax, (metric, title, unit, _) in zip(axes.flat, PANELS):
    box_panel(ax, metric, title, unit, short=True)
fig.text(0.01, 0.005, NOTE, fontsize=9, color=TEXT2)
fig.tight_layout(rect=(0, 0.045, 1, 1))
fig.savefig(OUT / 'steps_overview.png', dpi=200, facecolor=SURFACE)
plt.close(fig)

# spurs: median line + min-max band per tone (3 series -> legend + direct labels)
fig, ax = plt.subplots(figsize=(12, 4.8))
xs = list(range(1, len(STEPS) + 1))
ends = []
for hz, color in SPUR_COLORS.items():
    st_ = [values(c, f'spur{hz}_db') for _, c, _ in STEPS]
    med = [sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1:len(v) // 2 + 1]) / 2 for v in st_]
    lo, hi = [min(v) for v in st_], [max(v) for v in st_]
    ax.fill_between(xs, lo, hi, color=color, alpha=0.12, linewidth=0)
    ax.plot(xs, med, color=color, linewidth=2, marker='o', markersize=7, markeredgecolor=SURFACE,
            markeredgewidth=1.5, label=f'{hz} Hz', zorder=3)
    ends.append([med[-1], hz])
ends.sort(reverse=True)                            # direct labels, pushed apart by >= 1.6 dB
for i in range(1, len(ends)):
    ends[i][0] = min(ends[i][0], ends[i - 1][0] - 1.6)
for y, hz in ends:
    ax.text(xs[-1] + 0.12, y, f'{hz} Hz', va='center', color=TEXT, fontsize=10)
off = [i + 1 for i, s in enumerate(STEPS) if not s[2]]
for x in off:
    ax.axvspan(x - 0.4, x + 0.4, color=OFFPATH, alpha=0.15, linewidth=0)
    ax.text(x, ax.get_ylim()[1], '反效果\n（未累加）', ha='center', va='top', fontsize=8.5, color=TEXT2)
ax.set_xticks(xs, [s[0] for s in STEPS], fontsize=9)
ax.set_xlim(0.5, len(STEPS) + 0.9)
ax.set_ylabel('相對於訊號 (dB)', color=TEXT2)
ax.set_title('頻譜小峰：213 / 287 / 463 Hz（= 250 Hz guest tick ± 37 Hz、500 − 37 Hz）', loc='left', color=TEXT, fontsize=13)
ax.legend(loc='lower left', frameon=False, ncol=3)
fig.text(0.01, 0.01, '線 = 中位數；色帶 = 最小～最大；越低越好', fontsize=8.5, color=TEXT2)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(OUT / 'steps_spurs.png', dpi=200, facecolor=SURFACE)
plt.close(fig)
print('wrote', sorted(p.name for p in OUT.glob('*.png')))
