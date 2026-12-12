#!/usr/bin/env python3
"""One 180 s CPU trial in the current hardware mode, without profile writes."""
import argparse
import csv
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import time

from profile_indicator import MODES, read_mode
from tm2121 import LOGS, SYS, command, log, now, read, require, save_json

cpu = runpy.run_path(str(Path(__file__).with_name('cpu-profiles.py')))
LOAD = [*cpu['WORKLOAD']]
LOAD[LOAD.index('60s')] = '180s'
FIELDS = ['Time_Of_Day_Seconds', 'Busy%', 'Bzy_MHz', 'CoreThr', 'PkgWatt']
METER = ['/usr/bin/pkexec', '--disable-internal-agent', '/usr/bin/turbostat', '--no-msr',
         '--quiet', '--Summary', '--show', ','.join(FIELDS), '--interval', '1',
         '--num_iterations', '188']
AC = SYS / 'class/power_supply/ADP1/online'
EPP = SYS / 'devices/system/cpu/cpufreq/policy0/energy_performance_preference'


def sample(sensor):
    row = dict(utc=now(), epoch_s=time.time(), stnm=read_mode(), ac=read(AC),
               tuned=read(Path('/etc/tuned/active_profile')), epp=read(EPP),
               package_c=int(read(sensor)) / 1000)
    for name, zone in [('mmio', 'intel-rapl-mmio:0'), ('msr', 'intel-rapl:0')]:
        root = SYS / 'class/powercap' / zone
        for n, label in enumerate(['pl1', 'pl2', 'pl4']):
            row[f'{name}_{label}_w'] = int(read(root / f'constraint_{n}_power_limit_uw')) / 1e6
        row[f'{name}_pl1_window_s'] = int(read(root / 'constraint_0_time_window_us')) / 1e6
    return row


def verify(row, mode, baseline):
    require(row['stnm'] == mode and row['ac'] == '1', 'Изменился режим или питание.')
    require(row['tuned'] == 'balanced' and row['epp'] == baseline['epp'], 'Изменилась политика ОС.')
    require(row['package_c'] < 95, 'Остановка при температуре CPU от 95 °C.')


def run(out, mode, target=None):
    require(os.geteuid() != 0, 'Запускайте от обычного пользователя.')
    require(len(os.sched_getaffinity(0)) == 16, 'Нужны все 16 логических процессоров.')
    require(out.parent == LOGS and out.name.startswith('tm2121-sustained-'), 'Нужен каталог серии в logs/.')
    sensor = cpu['temperature_file']()
    baseline = sample(sensor)
    verify(baseline, mode, baseline)
    name = MODES[mode][0]
    run_dir = out / name
    run_dir.mkdir()
    if target is None and mode != '0x02':
        target = json.loads((out / 'Silent/start.json').read_text())['start_c']
    log(run_dir, f'{name}, охлаждение, ориентир {target}, сейчас {baseline["package_c"]} °C.')
    start_c = cpu['await_temperature'](sensor, target)
    before = sample(sensor)
    verify(before, mode, baseline)
    meta = dict(profile=name, reference_c=target, kernel=os.uname().release,
                packages=command('rpm', '-q', 'stress-ng', 'kernel-tools', 'tuned'),
                load=LOAD, meter=METER, initial=before, start_c=start_c, sensor=str(sensor),
                thermal=cpu['thermal_counters'](), limits=cpu['rapl_limits'](),
                platform_profile=read(SYS / 'firmware/acpi/platform_profile'))
    save_json(run_dir, 'preflight.json', meta)
    log(run_dir, 'Ожидание авторизации счётчиков turbostat.')
    with (run_dir / 'turbostat.log').open('x') as raw:
        meter = subprocess.Popen(METER, stdout=raw, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 90
        while True:
            text = (run_dir / 'turbostat.log').read_text()
            if any(line.split() == FIELDS for line in text.splitlines()):
                break
            require(meter.poll() is None and time.monotonic() < deadline,
                    f'Не получены все счётчики. {text[-400:]}')
            time.sleep(.1)
        initial = sample(sensor)
        verify(initial, mode, baseline)
        require(abs(initial['package_c'] - (target or start_c)) <= 3,
                'Перед нагрузкой температура вышла из диапазона.')
        log(run_dir, f'{name}, старт {initial["package_c"]} °C, 180 с.')
        with (run_dir / 'stress-ng.log').open('x') as output, (run_dir / 'samples.csv').open('x') as f:
            writer = csv.DictWriter(f, fieldnames=['elapsed_s', *initial])
            writer.writeheader()
            start = time.monotonic()
            proc = subprocess.Popen(LOAD, stdout=output, stderr=subprocess.STDOUT,
                                    env={**os.environ, 'LC_ALL':'C'}, start_new_session=True)
            try:
                save_json(run_dir, 'start.json', dict(start_c=initial['package_c'], sample=initial))
                tick = 0
                while proc.poll() is None:
                    elapsed = time.monotonic() - start
                    row = sample(sensor)
                    writer.writerow(dict(elapsed_s=round(elapsed, 4), **row))
                    f.flush()
                    verify(row, mode, baseline)
                    require(meter.poll() is None, 'Сбор мощности завершился преждевременно.')
                    if tick % 30 == 0:
                        log(run_dir, f'{name} {elapsed:.1f} с, {row["package_c"]} °C, MMIO {row["mmio_pl1_w"]}/{row["mmio_pl2_w"]} Вт')
                    tick += 1
                    time.sleep(max(0, start + tick - time.monotonic()))
                require(proc.returncode == 0, 'Ошибка stress-ng.')
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=10)
        end = sample(sensor)
        after = cpu['thermal_counters']()
        verify(end, mode, baseline)
        require(meter.wait(timeout=20) == 0, 'Ошибка turbostat.')
        save_json(run_dir, 'end.json', dict(sample=end, thermal=after,
                  platform_profile=read(SYS / 'firmware/acpi/platform_profile'),
                  thermal_delta={k: v - meta['thermal'][k] for k,v in after.items() if v != meta['thermal'][k]}))
        log(run_dir, f'{name} завершён.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('mode', choices=MODES)
    parser.add_argument('--reference-c', type=int, help='Центр стартового диапазона ±3 °C')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    run(args.out.resolve(strict=True), args.mode, args.reference_c)
