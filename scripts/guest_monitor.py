#!/usr/bin/env python3
"""Per-second monitor INSIDE the guest (read-only, stdlib only). One JSON object per line.

Usage (in the guest): taskset -c 0 python3 guest_monitor.py OUT.jsonl
Each line: guest wall time, cumulative /proc/interrupts and /proc/softirqs per guest CPU, and
thr_run[cpu] = {"comm|tid": ms} run time in the last second of every guest thread whose last CPU
(at the end of the second) is that CPU. Same approximation as the host monitor: short-lived threads
that exit within a second are missed, and a thread is attributed to the CPU it was on at the end.
"""
import json
import os
import sys
import time

out = sys.argv[1]


def table(path):
    with open(path) as f:
        cols = [int(h[3:]) for h in f.readline().split()]
        res = {c: {} for c in cols}
        for line in f:
            p = line.split()
            if not p:
                continue
            key = p[0].rstrip(':')
            name = f"{key}:{p[-1]}" if key.isdigit() else key
            for i, c in enumerate(cols):
                if i + 1 < len(p) and p[i + 1].isdigit():
                    res[c][name] = int(p[i + 1])
        return res


def thread_runs():
    res = {}
    for pd in os.scandir('/proc'):
        if not pd.name.isdigit():
            continue
        try:
            tasks = os.scandir(f'/proc/{pd.name}/task')
        except OSError:
            continue
        for td in tasks:
            try:
                with open(f'{td.path}/stat') as f:
                    st = f.read()
                with open(f'{td.path}/schedstat') as f:
                    run = int(f.read().split()[0])
            except (OSError, ValueError, IndexError):
                continue
            l, r = st.find('('), st.rfind(')')
            res[td.name] = (st[l + 1:r], run, int(st[r + 2:].split()[36]))
    return res


with open(out, 'w', buffering=1) as fo:
    nxt = time.monotonic()
    prev = thread_runs()
    while True:
        rec = dict(wall=time.time(), irq=table('/proc/interrupts'), soft=table('/proc/softirqs'))
        cur = thread_runs()
        tr = {}
        for tid, (comm, run, cpu) in cur.items():
            if tid in prev:
                d = run - prev[tid][1]
                if d > 0:
                    tr.setdefault(cpu, {})[f'{comm}|{tid}'] = round(d / 1e6, 3)
        rec['thr_run'] = tr
        prev = cur
        fo.write(json.dumps(rec, separators=(',', ':')) + '\n')
        nxt += 1.0
        time.sleep(max(0.0, nxt - time.monotonic()))
