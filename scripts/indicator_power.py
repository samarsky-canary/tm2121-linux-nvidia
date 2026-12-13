#!/usr/bin/env python3
"""Measure a running profile indicator against the same process paused."""
import csv
import os
from pathlib import Path
import signal
import sys
import tempfile
import time

from tm2121 import LOGS, SYS, now, read, require

BAT = SYS / 'class/power_supply/BAT0'
GPU = SYS / 'bus/pci/devices/0000:01:00.0/power'
PROFILE = SYS / 'kernel/tm2121_funr/stnm'
BLOCK = 45


def sample(proc):
    stat = read(proc / 'stat').split()
    usage = list(map(int, read(Path('/proc/stat')).splitlines()[0].split()[1:9]))
    return dict(utc=now(), monotonic_s=time.monotonic(), state=stat[2],
                process_s=(int(stat[13]) + int(stat[14])) / os.sysconf('SC_CLK_TCK'),
                total_ticks=sum(usage), idle_ticks=sum(usage[3:5]),
                ac=read(SYS / 'class/power_supply/ADP1/online'), status=read(BAT / 'status'),
                power_w=int(read(BAT / 'power_now')) / 1e6,
                energy_wh=int(read(BAT / 'energy_now')) / 1e6,
                brightness=read(SYS / 'class/backlight/intel_backlight/actual_brightness'),
                gpu=read(GPU / 'runtime_status'), tuned=read(Path('/etc/tuned/active_profile')))


def run(pid):
    proc = Path('/proc') / str(pid)
    fd = os.pidfd_open(pid)
    require((proc / 'cmdline').read_bytes().split(b'\0') == [b'python3', b'scripts/profile_indicator.py', b'']
            and (proc / 'cwd').resolve() == LOGS.parent and proc.stat().st_uid == os.getuid(),
            'Требуется запущенный индикатор из этого проекта.')
    baseline = sample(proc)
    require(baseline['state'] in ('S','R') and baseline['ac'] == '0', 'Проверьте питание и процесс.')
    out = Path(tempfile.mkdtemp(prefix='tm2121-indicator-', dir=LOGS))
    print(out, flush=True)
    initial = read(PROFILE)
    paused = False
    try:
        with (out / 'samples.csv').open('x') as stream:
            writer = csv.DictWriter(stream, fieldnames=['block','active','sec','stnm',*baseline])
            writer.writeheader()
            for block, active in enumerate((1,0,0,1,0,1,1,0), 1):
                if active == paused:
                    if active:
                        signal.pidfd_send_signal(fd, signal.SIGCONT)
                        paused = False
                    else:
                        paused = True
                        signal.pidfd_send_signal(fd, signal.SIGSTOP)
                start = time.monotonic()
                print(block, 'active' if active else 'paused', flush=True)
                for sec in range(BLOCK):
                    time.sleep(max(0, start + sec - time.monotonic()))
                    row = sample(proc)
                    stnm = read(PROFILE) if sec in (0, BLOCK-1) else ''
                    writer.writerow(dict(block=block, active=active, sec=sec, stnm=stnm, **row))
                    stream.flush()
                    require(row['ac'] == '0' and (not stnm or stnm == initial), 'Изменились условия.')
                    if sec:
                        require((row['state'] == 'T') == paused, 'Неожиданное состояние процесса.')
                time.sleep(max(0, start + BLOCK - time.monotonic()))
    finally:
        if paused:
            signal.pidfd_send_signal(fd, signal.SIGCONT)
        os.close(fd)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    signal.signal(signal.SIGHUP, signal.default_int_handler)
    run(int(sys.argv[1]))
