#!/usr/bin/env python3
"""Per-second host monitor (read-only, stdlib only). Writes one JSON object per line.

Usage: monitor_host.py OUT.jsonl QEMU_PID CPU [CPU ...]

Each line: wall time, monotonic time, and cumulative counters
  irq[cpu][name]     every /proc/interrupts line (numbered IRQs + LOC/RES/CAL/TLB/...) for the given CPUs
  soft[cpu][name]    /proc/softirqs for the given CPUs
  thr                package_throttle_count (cpu0) and core_throttle_count for the given CPUs
  vcpu[comm]         [run_ns, wait_ns, timeslices, last_cpu] of each QEMU "CPU n/KVM" thread
  thr_run[cpu]       {"comm|tid": ms} run time in the last second of every host thread whose last CPU
                     (at the end of the second) is one of the given CPUs; from /proc/*/task/*/schedstat.
                     Approximate: a thread that ran on CPU 3 and then moved elsewhere within the same
                     second is attributed to the CPU it was on at the end of the second.
The analysis takes per-second differences. Run it on housekeeping CPUs (taskset) to stay out of the way.
"""
import json
import os
import sys
import time

out, qpid, cpus = sys.argv[1], sys.argv[2], [int(c) for c in sys.argv[3:]]
SYS = '/sys/devices/system/cpu'


def interrupts():
    with open('/proc/interrupts') as f:
        header = f.readline().split()
        col = {int(h[3:]): i + 1 for i, h in enumerate(header)}   # CPUn -> field index
        res = {c: {} for c in cpus}
        for line in f:
            p = line.split()
            if not p:
                continue
            key = p[0].rstrip(':')
            # name: numbered IRQs -> "num:last-field(device)", others -> "LOC" etc.
            name = f"{key}:{p[-1]}" if key.isdigit() else key
            for c in cpus:
                i = col[c]
                if i < len(p) and p[i].isdigit():
                    res[c][name] = int(p[i])
        return res


def softirqs():
    with open('/proc/softirqs') as f:
        header = f.readline().split()
        col = {int(h[3:]): i + 1 for i, h in enumerate(header)}
        res = {c: {} for c in cpus}
        for line in f:
            p = line.split()
            for c in cpus:
                res[c][p[0].rstrip(':')] = int(p[col[c]])
        return res


def read_int(path):
    try:
        with open(path) as f:
            return int(f.read())
    except OSError:
        return None


def vcpus():
    res = {}
    base = f'/proc/{qpid}/task'
    for tid in os.listdir(base):
        try:
            with open(f'{base}/{tid}/comm') as f:
                comm = f.read().strip()
            if not comm.startswith('CPU '):
                continue
            with open(f'{base}/{tid}/schedstat') as f:
                run, wait, slices = (int(x) for x in f.read().split())
            with open(f'{base}/{tid}/stat') as f:
                last_cpu = int(f.read().rsplit(')', 1)[1].split()[36])   # field 39 (processor)
            res[comm] = [run, wait, slices, last_cpu]
        except (OSError, ValueError):
            pass
    return res


def thread_runs():
    """{tid: (comm, run_ns, last_cpu)} for every thread on the host (user and kernel)."""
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
        rec = dict(wall=time.time(), mono=time.monotonic(), irq=interrupts(), soft=softirqs(),
                   thr=dict(pkg_cpu0=read_int(f'{SYS}/cpu0/thermal_throttle/package_throttle_count'),
                            **{f'core_cpu{c}': read_int(f'{SYS}/cpu{c}/thermal_throttle/core_throttle_count') for c in cpus}),
                   vcpu=vcpus(),
                   mhz={c: read_int(f'{SYS}/cpu{c}/cpufreq/scaling_cur_freq') // 1000 for c in cpus})
        cur = thread_runs()
        tr = {c: {} for c in cpus}
        for tid, (comm, run, cpu) in cur.items():
            if cpu in tr and tid in prev:
                d = run - prev[tid][1]
                if d > 0:
                    tr[cpu][f'{comm}|{tid}'] = round(d / 1e6, 3)
        rec['thr_run'] = tr
        prev = cur
        fo.write(json.dumps(rec, separators=(',', ':')) + '\n')
        nxt += 1.0
        time.sleep(max(0.0, nxt - time.monotonic()))
