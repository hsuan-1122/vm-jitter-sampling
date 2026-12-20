#!/usr/bin/env python3
"""Diagnostic analysis for scripts/diag_kvm_exits.sh.
Matches each sampler overrun (results/step3b/diag_kvmexit/overrun_events.csv) to
 (1) vCPU1's KVM exits from `perf script` (results/diag_kvm/exits_script.txt, CLOCK_MONOTONIC) and
 (2) the 1-second SMI counts from turbostat (results/diag_kvm/turbostat.txt).
Writes results/diag_kvm/stall_vs_exit_smi.csv and prints a summary."""
import csv, datetime, re, sys
D = 'results/diag_kvm'; M = 'results/step3b/diag_kvmexit'
ref = open(f'{D}/clock_ref.txt').read().split(); off = float(ref[1]) - float(ref[3])      # wall - mono
q = [l for l in open(f'{M}/env/host.txt') if 'CPU 1/KVM' in l]
pat = re.compile(r'^\s*(\d+)\s+\[(\d+)\]\s+([\d.]+):\s+kvm:(kvm_entry|kvm_exit):\s*(.*)$')
per = {}
for line in open(f'{D}/exits_script.txt'):
    m = pat.match(line)
    if m: per.setdefault(m.group(1), []).append((float(m.group(3)), m.group(4), m.group(5)))
tid = max(per, key=lambda k: len(per[k]))            # vCPU1 (sampler's vCPU) has by far the most exits
outg = []; last_exit = None; reason = None
for t, e, rest in per[tid]:
    if e == 'kvm_exit': last_exit, reason = t, rest.split()[1]
    elif last_exit is not None: outg.append((last_exit + off, t - last_exit, reason))
L = open(f'{D}/turbostat.txt').read().splitlines(); smi = []
for i, l in enumerate(L):
    if l.startswith('Time_Of_Day') and i + 1 < len(L):
        t, s = L[i + 1].split(); smi.append((float(t), int(s)))
smi_end = [t for t, s in smi if s > 0]
rows = []
for r in csv.DictReader(open(f'{M}/overrun_events.csv')):
    ht = datetime.datetime.fromisoformat(r['host_time']).timestamp()
    near = [(s, d, rs) for s, d, rs in outg if abs(s - ht) < 0.2]
    s, d, rs = max(near, key=lambda x: x[1])
    smi_hit = any(t - 1.002 <= s <= t for t in smi_end)
    rows.append(dict(host_time=r['host_time'], max_lateness_us=r['max_lateness_us'], longest_exit_reason=rs,
                     longest_exit_us=round(d * 1e6), exit_time_minus_event_s=round(s - ht, 3), smi_in_same_second=smi_hit))
with open(f'{D}/stall_vs_exit_smi.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows: print(r)
rt = [float(x['host_start']) for x in csv.DictReader(open(f'{M}/run_times.csv'))]
in_runs = [t for t in smi_end if any(a <= t - 0.5 <= a + 60 for a in rt)]
print(f'vCPU tid {tid}; SMI seconds total {len(smi_end)} of {len(smi)}; inside runs {len(in_runs)}; '
      f'stalls {len(rows)}, with SMI in same second {sum(r["smi_in_same_second"] for r in rows)}')
print('gaps between SMI seconds (s):', [round(b - a, 3) for a, b in zip(smi_end, smi_end[1:])])
