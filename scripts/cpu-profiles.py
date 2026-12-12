#!/usr/bin/env python3
import argparse
import errno
import json
import os
import select
import signal
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

from tm2121 import BUS, EVENT, LOGS, SYS, append, command, log, now, power_sources, read, require, save_json, service_states


INPUT_EVENT = struct.Struct('@llHHi')
WORKLOAD = ('stress-ng', '--cpu', '16', '--cpu-method', 'int64', '--timeout', '60s', '--metrics-brief')
TURBOSTAT = ('turbostat', '--no-msr', '--quiet', '--Summary', '--show', 'Busy%,Bzy_MHz,CoreThr,PkgWatt')


def temperature_file():
    paths = [label.with_name(label.name.replace('_label', '_input'))
             for label in (SYS / 'devices/platform').glob('coretemp.*/hwmon/hwmon*/temp*_label')
             if read(label) == 'Package id 0']
    require(len(paths) == 1, 'Датчик температуры CPU Package не найден однозначно.')
    return paths[0]


def thermal_counters():
    thermal = (SYS / 'devices/system/cpu').glob('cpu[0-9]*/thermal_throttle/*')
    return {str(p.relative_to(SYS)): int(read(p)) for p in sorted(thermal)
            if p.name.endswith(('_count', '_total_time_ms'))}


def rapl_limits():
    limits = {}
    powercap = SYS / 'class/powercap'
    for zone in ('intel-rapl:0', 'intel-rapl-mmio:0'):
        for path in sorted((powercap / zone).glob('constraint_*')):
            if not path.name.endswith(('_name', '_power_limit_uw', '_time_window_us')):
                continue
            key = str(path.relative_to(SYS))
            try:
                limits[key] = read(path)
            except OSError as err:
                if err.errno != errno.ENODATA:
                    raise
                limits[key] = None
    return limits


def settings():
    return {'services': service_states(), 'tuned': command('tuned-adm', 'active'),
            'profile': read(SYS / 'firmware/acpi/platform_profile')}


def require_ac():
    require(power_sources().get('ADP1') == '1', 'Штатная зарядка должна быть подключена во всех пробах.')


def next_press(fd):
    until = time.monotonic() + 180
    scan = None
    while time.monotonic() < until:
        require_ac()
        ready, _, _ = select.select([fd, sys.stdin], [], [], 0.5)
        if sys.stdin in ready:
            if sys.stdin.readline().strip() in ('', 'stop'):
                raise KeyboardInterrupt
        if fd not in ready:
            continue
        data = os.read(fd, INPUT_EVENT.size)
        require(len(data) == INPUT_EVENT.size, 'Устройство ввода стало недоступно.')
        _, _, kind, code, value = INPUT_EVENT.unpack(data)
        if (kind, code) == (4, 4):  # EV_MSC / MSC_SCAN
            scan = value & 0xffffffff
        elif kind == 0:  # EV_SYN
            scan = None
        elif (kind, code, value) == (1, 0x2bd, 1):  # EV_KEY / KEY_PERFORMANCE / press
            require(scan is not None, 'Для Fn+K не пришёл MSC_SCAN.')
            return scan
    raise RuntimeError('Истекло время ожидания Fn+K.')


def await_temperature(sensor, target):
    readings = []
    until = time.monotonic() + 240
    while time.monotonic() < until:
        require_ac()
        value = int(read(sensor)) / 1000
        readings.append(value)
        if len(readings) >= 3:
            window = readings[-3:]
            if (target is None and max(window) - min(window) <= 3
                    or target is not None and all(abs(t - target) <= 3 for t in window)):
                return statistics.median(window)
        time.sleep(1)
    raise RuntimeError(f'Температура не вошла в общий диапазон {target} ± 3 °C.')


def trial(out, index, scan, reference, sensor, expected):
    label = f'fnk-{index}'
    start = await_temperature(sensor, reference)
    before = settings()
    require(before['services'] == expected['services'] and before['tuned'] == expected['tuned'],
            'Состояние TuneD изменилось перед пробой.')
    throttling_before = thermal_counters()
    limits_before = rapl_limits()
    record = {'time': now(), 'label': label, 'msc_scan': f'{scan:08x}',
              'event_prefix': scan.to_bytes(4, 'little').hex(' '), 'initial_temperature_c': start,
              'before': before, 'rapl_limits_before': limits_before, 'thermal_before': throttling_before}
    timeline = out / f'{label}-timeline.jsonl'
    log(out, f'{label}: MSC_SCAN=0x{scan:08x}, EVBU[2]=0x{(scan >> 16) & 0xff:02x}, старт {start:g} °C, нагрузка 60 с.')
    temps = []
    with (out / f'{label}-turbostat.log').open('w') as stream:
        proc = subprocess.Popen([*TURBOSTAT, '--', *WORKLOAD], stdout=stream, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            while proc.poll() is None:
                require_ac()
                t = int(read(sensor)) / 1000
                temps.append(t)
                append(out, timeline.name, json.dumps({'time': now(), 'package_c': t, 'limits': rapl_limits()}))
                time.sleep(1)
            require(proc.returncode == 0, f'turbostat/stress-ng вернул {proc.returncode}.')
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=10)
    log_text = (out / f'{label}-turbostat.log').read_text().splitlines()
    columns = ('Busy%', 'Bzy_MHz', 'CoreThr', 'PkgWatt')
    header = next((i for i, line in enumerate(log_text) if tuple(line.split()) == columns), None)
    require(header is not None and header + 1 < len(log_text), 'turbostat не вернул все требуемые метрики.')
    after = settings()
    final_thermal = thermal_counters()
    require(after['services'] == expected['services'] and after['tuned'] == expected['tuned'],
            'Состояние TuneD изменилось во время пробы.')
    require_ac()
    record.update(after=after, turbostat=dict(zip(columns, map(float, log_text[header + 1].split()))),
                  peak_temperature_c=max(temps), rapl_limits_after=rapl_limits(), thermal_after=final_thermal,
                  thermal_delta={key: final_thermal[key] - value for key, value in throttling_before.items()
                                 if key in final_thermal and final_thermal[key] != value})
    save_json(out, f'{label}.json', record)
    log(out, f'{label}: проба завершена. {record["turbostat"]}, пик {max(temps):g} °C.')
    return start


def main():
    parser = argparse.ArgumentParser(description='Три нагрузки CPU после Fn+K со штатными драйверами')
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    out = args.out.resolve(strict=True)
    require(out.parent == LOGS and out.name.startswith('tm2121-cpu-') and out.is_dir(), 'Укажите каталог CPU-сессии в logs/.')
    require(os.geteuid() == 0, 'Для APERF/MPERF и пассивного чтения evdev нужен root.')
    require(len(os.sched_getaffinity(0)) == 16, 'Для сравнения нужны все 16 логических процессоров.')
    require_ac()
    sensor = temperature_file()
    expected = settings()
    require(all(v.get('ActiveState') in ('active', 'inactive') for v in expected['services'].values()),
            'Состояние TuneD не удалось определить.')
    devices = list((BUS / 'devices' / EVENT / 'input').glob('input*/event*'))
    require(len(devices) == 1, 'Входное устройство WMI не определено.')
    require(not (out / 'baseline.json').exists(), 'Каталог уже использовался. Выберите новый.')
    save_json(out, 'baseline.json', {'time': now(), 'settings': expected, 'workload': WORKLOAD,
                                     'temperature_sensor': str(sensor), 'initial_rapl_limits': rapl_limits()})
    fd = os.open(Path('/dev/input') / devices[0].name, os.O_RDONLY | os.O_NONBLOCK)
    reference = None
    try:
        for index in range(1, 4):
            if reference is not None:
                log(out, f'Охлаждение до {reference:g} ± 3 °C перед пробой {index}.')
                await_temperature(sensor, reference)
            while select.select([fd], [], [], 0)[0]:
                os.read(fd, INPUT_EVENT.size * 32)
            log(out, f'Можно нажать Fn+K один раз для пробы {index}/3.')
            scan = next_press(fd)
            time.sleep(2)
            start = trial(out, index, scan, reference, sensor, expected)
            if reference is None:
                reference = start
    finally:
        os.close(fd)
    save_json(out, 'completed.json', {'time': now(), 'settings': settings()})


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, KeyboardInterrupt) as err:
        print(f'Ошибка: {err or "прервано"}', file=sys.stderr)
        sys.exit(1)
