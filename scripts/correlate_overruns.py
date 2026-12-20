#!/usr/bin/env python3
"""Line up every overrun event with the per-second host records (stdlib only).

Usage: scripts/correlate_overruns.py OUT LABEL
Inputs : OUT/monitor.jsonl (monitor_host.py), OUT/run_times.csv (measure_step.sh),
         OUT/runs/LABEL_r0N/{metadata.json,samples.csv}
Outputs: OUT/overrun_events.csv       one row per overrun event with the host counters of that second
         OUT/overrun_correlation.csv  per counter: event-second mean vs normal-second mean, and how often
                                      the counter was above its normal 95th percentile in event seconds

Timing: event host time = guest metadata created_utc - (guest - host clock offset) + 0.1 s + index * T.
The sampler starts ~0.1 s after created_utc plus a few ms of process start, so the mapping is good to
about +-0.2 s; per-second bins are used, so treat single-event matches as approximate.
"""
import csv
import json
import statistics as st
import sys
from datetime import datetime
from pathlib import Path

out, label = Path(sys.argv[1]), sys.argv[2]
recs = [json.loads(l) for l in (out / 'monitor.jsonl').open()]
walls = [r['wall'] for r in recs]


def flat(r):
    d = {}
    for c, m in r['irq'].items():
        for k, v in m.items():
            d[f'irq_cpu{c}_{k}'] = v
    for c, m in r['soft'].items():
        for k, v in m.items():
            d[f'soft_cpu{c}_{k}'] = v
    for k, v in r['thr'].items():
        if v is not None:
            d[f'throttle_{k}'] = v
    for comm, (run, wait, slices, _) in r['vcpu'].items():
        n = comm.split()[1].split('/')[0]
        d[f'vcpu{n}_wait_ms'] = wait / 1e6
        d[f'vcpu{n}_run_ms'] = run / 1e6
        d[f'vcpu{n}_slices'] = slices
    return d


flats = [flat(r) for r in recs]
# per-second deltas: delta[i] covers walls[i] .. walls[i+1]
deltas = []
for a, b in zip(flats, flats[1:]):
    deltas.append({k: b[k] - a.get(k, 0) for k in b})
last_cpu = [{c.split()[1].split('/')[0]: v[3] for c, v in r['vcpu'].items()} for r in recs[1:]]
# per-second run time per thread on the monitored CPUs (only from Step 2 on; older monitor files lack it)
thr_sec = [r.get('thr_run') for r in recs[1:]]
HAS_THR = any(thr_sec)


def by_comm(m):
    """{'comm|tid': ms} -> {comm: ms} summed over threads with the same name"""
    out = {}
    for k, v in m.items():
        c = k.rsplit('|', 1)[0]
        out[c] = out.get(c, 0) + v
    return out


def top_threads(s, cpu, n=3):
    m = (thr_sec[s] or {}).get(str(cpu), {})
    m = {k: v for k, v in by_comm(m).items() if not k.startswith('CPU ')}   # vCPU threads excluded
    return ' '.join(f'{k}={v:.1f}ms' for k, v in sorted(m.items(), key=lambda x: -x[1])[:n])


def second_of(t):
    lo, hi = 0, len(walls) - 1
    if t < walls[0] or t >= walls[-1]:
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if walls[mid] <= t:
            lo = mid
        else:
            hi = mid
    return lo


times = {int(r['run']): r for r in csv.DictReader((out / 'run_times.csv').open())}
event_rows, event_secs, run_secs = [], set(), set()
for rd in sorted((out / 'runs').glob(f'{label}_r0*')):
    meta = json.loads((rd / 'metadata.json').read_text())
    rep = int(meta['repeat'])
    offset = float(times[rep]['guest_minus_host_s'])
    t0 = datetime.fromisoformat(meta['created_utc']).timestamp() - offset + 0.1
    period = int(meta['period_ns'])
    with (rd / 'samples.csv').open() as f:
        late = [int(r['actual_time_ns']) - int(r['target_time_ns']) for r in csv.DictReader(f)]
    s0, s1 = second_of(t0), second_of(t0 + len(late) * period / 1e9)
    if s1 is None and t0 + len(late) * period / 1e9 >= walls[-1]:
        s1 = len(walls) - 2          # run ended after the last monitor record: use the last full second
    if s0 is not None and s1 is not None:
        run_secs.update(range(s0, s1 + 1))
    i = 0
    while i < len(late):
        if late[i] >= period:
            j = i
            while j + 1 < len(late) and late[j + 1] >= period:
                j += 1
            t = t0 + i * period / 1e9
            s = second_of(t)
            row = dict(run=rd.name, start_index=i, host_time=datetime.fromtimestamp(t).isoformat(timespec='milliseconds'),
                       max_lateness_us=round(max(late[i:j + 1]) / 1000, 1), burst_len=j - i + 1, monitor_second=s)
            if s is not None and s < len(deltas):
                event_secs.add(s)
                d = deltas[s]
                row.update({k: round(v, 3) for k, v in d.items() if k.startswith(('vcpu', 'throttle'))})
                row.update({f'vcpu{n}_on_cpu': c for n, c in last_cpu[s].items()})
                busy = sorted(((v, k) for k, v in d.items() if k.startswith(('irq', 'soft')) and v), reverse=True)[:8]
                row['top_irq_softirq_that_second'] = ' '.join(f'{k}={v}' for v, k in busy)
                if HAS_THR:
                    row['top_threads_cpu3'] = top_threads(s, 3)
                    row['top_threads_cpu6'] = top_threads(s, 6)
            event_rows.append(row)
            i = j + 1
        else:
            i += 1

keys = sorted({k for r in event_rows for k in r})
first = ['run', 'start_index', 'host_time', 'max_lateness_us', 'burst_len', 'monitor_second']
with (out / 'overrun_events.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=first + [k for k in keys if k not in first])
    w.writeheader()
    w.writerows(event_rows)

normal = sorted((run_secs - event_secs) & set(range(len(deltas))))
events = sorted(event_secs & set(range(len(deltas))))
rows = []
for k in sorted({k for d in deltas for k in d}):
    nv = [deltas[s].get(k, 0) for s in normal]
    ev = [deltas[s].get(k, 0) for s in events]
    if not ev or not nv or (max(nv) == 0 and max(ev) == 0):
        continue
    p95 = sorted(nv)[int(0.95 * (len(nv) - 1))]
    hit = sum(v > p95 for v in ev) / len(ev)
    rows.append(dict(counter=k, normal_mean=round(st.mean(nv), 3), event_mean=round(st.mean(ev), 3),
                     ratio=round(st.mean(ev) / st.mean(nv), 2) if st.mean(nv) else None,
                     normal_p95=p95, event_hit_rate_above_p95=round(hit, 2)))
rows.sort(key=lambda r: r['event_hit_rate_above_p95'], reverse=True)
if HAS_THR and events and normal:
    trows = []
    for cpu in ('3', '6'):
        names = {k for s_ in events + normal for k in by_comm((thr_sec[s_] or {}).get(cpu, {}))}
        for n in names:
            ev = [by_comm((thr_sec[s_] or {}).get(cpu, {})).get(n, 0) for s_ in events]
            nv = [by_comm((thr_sec[s_] or {}).get(cpu, {})).get(n, 0) for s_ in normal]
            trows.append(dict(cpu=cpu, thread=n, event_mean_ms=round(st.mean(ev), 3), normal_mean_ms=round(st.mean(nv), 3),
                              ratio=round(st.mean(ev) / st.mean(nv), 2) if st.mean(nv) else None,
                              event_seconds_present=round(sum(v > 0 for v in ev) / len(ev), 2),
                              normal_seconds_present=round(sum(v > 0 for v in nv) / len(nv), 2)))
    trows.sort(key=lambda r: (r['cpu'], -r['event_mean_ms']))
    with (out / 'overrun_threads.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(trows[0]))
        w.writeheader()
        w.writerows(trows)
    print('top threads on CPU 3/6 in overrun seconds (vCPU threads excluded), ms per second:')
    print(f"  {'cpu':3s} {'thread':28s} {'overrun_s':>9s} {'normal_s':>9s} {'ratio':>6s} {'present ev/normal':>18s}")
    for cpu in ('3', '6'):
        for r in [r for r in trows if r['cpu'] == cpu and not r['thread'].startswith('CPU ')][:8]:
            print(f"  {cpu:3s} {r['thread'][:28]:28s} {r['event_mean_ms']:9.2f} {r['normal_mean_ms']:9.2f} {str(r['ratio']):>6s} "
                  f"{r['event_seconds_present']:>8.2f} / {r['normal_seconds_present']:.2f}")
# ---------- guest-side threads (only when guest_monitor.jsonl exists, Step 3b on) ----------
gfile = out / 'guest_monitor.jsonl'
if gfile.exists():
    grecs = [json.loads(l) for l in gfile.open()]
    gwalls = [r['wall'] for r in grecs]

    def gsec(t):
        if t < gwalls[0] or t >= gwalls[-1]:
            return None
        lo, hi = 0, len(gwalls) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if gwalls[mid] <= t else (lo, mid)
        return lo

    gthr = [r.get('thr_run', {}) for r in grecs[1:]]          # gthr[s] covers gwalls[s]..gwalls[s+1]
    SKIP = ('sampler',)                                       # the sampler itself
    gev, grun = set(), set()
    per_event = []
    for rd in sorted((out / 'runs').glob(f'{label}_r0*')):
        meta = json.loads((rd / 'metadata.json').read_text())
        t0 = datetime.fromisoformat(meta['created_utc']).timestamp() + 0.1   # guest clock, no offset needed
        period = int(meta['period_ns'])
        with (rd / 'samples.csv').open() as f:
            late = [int(r['actual_time_ns']) - int(r['target_time_ns']) for r in csv.DictReader(f)]
        a, b = gsec(t0), gsec(t0 + len(late) * period / 1e9)
        if b is None and t0 + len(late) * period / 1e9 >= gwalls[-1]:
            b = len(gwalls) - 2
        if a is not None and b is not None:
            grun.update(range(a, b + 1))
        i = 0
        while i < len(late):
            if late[i] >= period:
                j = i
                while j + 1 < len(late) and late[j + 1] >= period:
                    j += 1
                s_ = gsec(t0 + i * period / 1e9)
                if s_ is not None and s_ < len(gthr):
                    gev.add(s_)
                    tops = {}
                    for cpu, m in gthr[s_].items():
                        m2 = {}
                        for k, v in m.items():
                            n = k.rsplit('|', 1)[0]
                            if n not in SKIP:
                                m2[n] = m2.get(n, 0) + v
                        tops[cpu] = ' '.join(f'{k}={v:.1f}ms' for k, v in sorted(m2.items(), key=lambda x: -x[1])[:4])
                    per_event.append(dict(run=rd.name, start_index=i, max_lateness_us=round(max(late[i:j + 1]) / 1000, 1),
                                          guest_cpu0_top=tops.get('0', ''), guest_cpu1_top=tops.get('1', '')))
                i = j + 1
            else:
                i += 1
    gnormal = sorted((grun - gev) & set(range(len(gthr))))
    gevents = sorted(gev & set(range(len(gthr))))
    with (out / 'guest_overrun_events.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['run', 'start_index', 'max_lateness_us', 'guest_cpu0_top', 'guest_cpu1_top'])
        w.writeheader()
        w.writerows(per_event)
    grows = []
    if gevents and gnormal:
        for cpu in ('0', '1'):
            def bc(s_):
                m2 = {}
                for k, v in gthr[s_].get(cpu, {}).items():
                    n = k.rsplit('|', 1)[0]
                    m2[n] = m2.get(n, 0) + v
                return m2
            names = {n for s_ in gevents + gnormal for n in bc(s_)}
            for n in names:
                ev = [bc(s_).get(n, 0) for s_ in gevents]
                nv = [bc(s_).get(n, 0) for s_ in gnormal]
                grows.append(dict(guest_cpu=cpu, thread=n, event_mean_ms=round(st.mean(ev), 3), normal_mean_ms=round(st.mean(nv), 3),
                                  ratio=round(st.mean(ev) / st.mean(nv), 2) if st.mean(nv) else None,
                                  event_seconds_present=round(sum(v > 0 for v in ev) / len(ev), 2),
                                  normal_seconds_present=round(sum(v > 0 for v in nv) / len(nv), 2)))
        grows.sort(key=lambda r: (r['guest_cpu'], -r['event_mean_ms']))
        with (out / 'guest_overrun_threads.csv').open('w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(grows[0]))
            w.writeheader()
            w.writerows(grows)
    print(f'guest: {len(per_event)} events in {len(gevents)} guest seconds; {len(gnormal)} normal guest seconds')
    print('top GUEST threads per guest CPU in overrun seconds, ms per second (sampler included as reference):')
    for cpu in ('0', '1'):
        for r in [r for r in grows if r['guest_cpu'] == cpu][:8]:
            print(f"  g{cpu}  {r['thread'][:34]:34s} {r['event_mean_ms']:9.2f} {r['normal_mean_ms']:9.2f} {str(r['ratio']):>6s} "
                  f"{r['event_seconds_present']:>6.2f} / {r['normal_seconds_present']:.2f}")

if not rows:
    (out / 'overrun_correlation.csv').write_text('no overrun events\n')
    print(f'{label}: {len(event_rows)} overrun events; nothing to correlate')
    sys.exit(0)
with (out / 'overrun_correlation.csv').open('w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f'{label}: {len(event_rows)} overrun events in {len(events)} distinct seconds; {len(normal)} normal seconds')
print('counter                                normal_mean  event_mean  ratio  hit>p95   (hit>p95 = share of event seconds above the normal 95th pct; 0.05 = chance)')
for r in rows[:15]:
    print(f"{r['counter']:38s} {r['normal_mean']:11.2f} {r['event_mean']:11.2f} {str(r['ratio']):>6s} {r['event_hit_rate_above_p95']:7.2f}")
