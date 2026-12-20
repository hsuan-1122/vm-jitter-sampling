"""Run the C scheduling probe or a Python/PyFtdi hardware measurement on Linux."""
import argparse
import ctypes
import hashlib
from importlib.metadata import version
import math
import os
import platform
import subprocess
import time
from pathlib import Path
from common import new_run, save_json, write_samples

class Timespec(ctypes.Structure):
    _fields_ = [('tv_sec', ctypes.c_long), ('tv_nsec', ctypes.c_long)]

def absolute_sleep():
    libc = ctypes.CDLL(None)
    fn = libc.clock_nanosleep
    fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(Timespec), ctypes.c_void_p]
    fn.restype = ctypes.c_int
    def sleep_until(ns):
        ts = Timespec(ns // 10**9, ns % 10**9)
        while True:
            rc = fn(time.CLOCK_MONOTONIC, 1, ctypes.byref(ts), None)
            if rc == 4:  # EINTR; retry same absolute deadline
                continue
            if rc:
                raise OSError(rc, os.strerror(rc))
            return
    return sleep_until

def adc_command(channel):
    return bytes([1, (8 | channel) << 4, 0])

def decode_adc(reply):
    if len(reply) != 3:
        raise ValueError('MCP3008 reply must contain 3 bytes')
    return ((reply[1] & 3) << 8) | reply[2]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True, help='New run directory; must not exist')
    p.add_argument('--mode', choices=['software', 'hardware'], default='software')
    p.add_argument('--rate', type=float, default=1000)
    p.add_argument('--seconds', type=float, default=10)
    p.add_argument('--tone', type=float, default=37, help='Known input tone in Hz')
    p.add_argument('--label', required=True, help='Experiment configuration ID')
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--notes', default='', help='Stress, pinning, kernel, USB topology, etc.')
    p.add_argument('--sampler', default=str(Path(__file__).with_name('sampler')))
    p.add_argument('--url', default='ftdi://ftdi:232h/1')
    p.add_argument('--channel', type=int, default=0)
    p.add_argument('--spi-hz', type=float, default=500000)
    a = p.parse_args()
    if platform.system() != 'Linux':
        p.error('Real collection requires Linux; use simulate.py for a portable demonstration')
    if not all(math.isfinite(x) for x in [a.rate, a.seconds, a.tone, a.spi_hz]):
        p.error('Numeric settings must be finite')
    if not (1 <= a.rate <= 1e6 and 0 < a.seconds <= 3600 and 0 < a.tone < a.rate / 2):
        p.error('Require rate 1..1e6 Hz, duration (0,3600] s, and 0 < tone < rate/2')
    period = int(math.floor(1e9 / a.rate + 0.5))
    n = int(a.seconds * 1e9 / period)
    if not 32 <= n <= 20000000 or not 0 <= a.channel <= 7 or not 10000 <= a.spi_hz <= 1000000:
        p.error('Require 32..20000000 samples, channel 0..7 and SPI 10 kHz..1 MHz')
    path, meta = new_run(a.out, mode=a.mode, label=a.label, repeat=a.repeat,
        requested_rate_hz=a.rate, rate_hz=1e9 / period, period_ns=period,
        seconds=a.seconds, tone_hz=a.tone, notes=a.notes,
        overrun_policy='catch_up_keep_all_targets',
        timestamp_semantics=('software_wakeup_virtual_sine' if a.mode == 'software' else 'host_call_brackets_not_adc_aperture'),
        kernel=platform.release(), affinity=sorted(os.sched_getaffinity(0)),
        scheduler=os.sched_getscheduler(0), priority=os.sched_getparam(0).sched_priority,
        clock='CLOCK_MONOTONIC', simulated=False)
    try:
        if a.mode == 'software':
            meta['sampler_sha256'] = hashlib.sha256(Path(a.sampler).read_bytes()).hexdigest()
            meta['sampler_source_sha256'] = hashlib.sha256(Path(__file__).with_name('sampler.c').read_bytes()).hexdigest()
            command = [str(Path(a.sampler).resolve()), str((path / 'samples.csv').resolve()),
                       str(a.rate), str(a.seconds), str(a.tone)]
            meta['command'] = command
            subprocess.run(command, check=True)
        else:
            from pyftdi.spi import SpiController
            meta.update(url=a.url, channel=a.channel, requested_spi_hz=a.spi_hz,
                        pyftdi_version=version('pyftdi'),
                        adc_bits=10, value_units='ADC codes 0..1023',
                        backend='Python ctypes absolute sleep + PyFtdi; compare only against same backend')
            controller = SpiController()
            try:
                controller.configure(a.url, cs_count=1)
                port = controller.get_port(cs=0, freq=a.spi_hz, mode=0)
                meta['actual_spi_hz'] = port.frequency
                command = adc_command(a.channel)
                port.exchange(command, duplex=True)  # USB warmup before epoch
                sleep_until = absolute_sleep()
                rows = [None] * n
                epoch = time.monotonic_ns() + 100000000
                for i in range(n):
                    target = i * period
                    sleep_until(epoch + target)
                    before = time.monotonic_ns() - epoch
                    reply = port.exchange(command, duplex=True)
                    after = time.monotonic_ns() - epoch
                    rows[i] = (i, target, before, after, decode_adc(reply))
                write_samples(path / 'samples.csv', rows)
            finally:
                controller.close()
        meta['status'] = 'complete'
    except BaseException as exc:
        meta['error'] = str(exc)
        raise
    finally:
        save_json(path / 'metadata.json', meta)

if __name__ == '__main__':
    main()
