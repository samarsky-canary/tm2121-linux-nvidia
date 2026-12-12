#!/usr/bin/env python3
import argparse
import csv
import json
import os
import select
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from tm2121 import BUS, EVENT, LOGS, boot_id, log, now, power_sources, require, save_json, sha256


GPU = '0000:01:00.0'
MODES = {0x00021601: 'silent', 0x00011601: 'balanced', 0x00031601: 'turbo'}
INPUT_EVENT = struct.Struct('@llHHi')
REASONS = ('active', 'supported', 'gpu_idle', 'applications_clocks_setting', 'sw_power_cap',
           'hw_slowdown', 'hw_thermal_slowdown', 'hw_power_brake_slowdown',
           'sw_thermal_slowdown', 'sync_boost', 'board_limit', 'reliability')
METRICS = ('power.draw', 'utilization.gpu', 'clocks.current.graphics', 'clocks.current.memory',
           'temperature.gpu', 'enforced.power.limit', 'pstate')
FIELDS = METRICS + tuple(f'clocks_event_reasons.{reason}' for reason in REASONS)
PRIME = dict(__NV_PRIME_RENDER_OFFLOAD='1', __GLX_VENDOR_LIBRARY_NAME='nvidia', __GL_SYNC_TO_VBLANK='0')


def query(*fields):
    result = subprocess.run(['nvidia-smi', '-i', GPU, f'--query-gpu={",".join(fields)}',
                             '--format=csv,noheader,nounits'], text=True, capture_output=True,
                            check=True, timeout=5)
    values, = csv.reader(result.stdout.splitlines(), skipinitialspace=True)
    return dict(zip(fields, values, strict=True))


def require_ac():
    require(power_sources().get('ADP1') == '1', 'ADP1 отключён. Серия прервана.')


def temperature():
    return float(query('temperature.gpu')['temperature.gpu'])


def scans(fd, timeout):
    if not select.select([fd], [], [], timeout)[0]:
        return []
    data = os.read(fd, INPUT_EVENT.size * 32)
    require(data and len(data) % INPUT_EVENT.size == 0, 'Поток событий Fn+K закрыт или неполон.')
    events = []
    for sec, usec, kind, code, value in INPUT_EVENT.iter_unpack(data):
        require((kind, code) != (0, 3), 'Потеря событий evdev (SYN_DROPPED).')
        if (kind, code) == (4, 4) and value in MODES:
            events.append({'time': now(), 'evdev_s': sec, 'evdev_us': usec,
                           'scan': f'0x{value:08x}', 'mode': MODES[value]})
    return events


def select_mode(fd, remaining, run):
    log(run, 'Нажмите Fn+K один раз. Остались режимы ' + ', '.join(sorted(remaining)) + '.')
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        require_ac()
        events = scans(fd, 0.5)
        if events:
            event = events[-1]
            log(run, f'Получен MSC_SCAN={event["scan"]}, {event["mode"]}.')
            if event['mode'] in remaining:
                return event
            log(run, 'Этот режим уже измерен. Нажмите Fn+K ещё раз.')
    raise RuntimeError('Истекло время ожидания Fn+K.')


def run_trial(run, name, args, event, fd, start_temperature):
    trial = run / name
    trial.mkdir()
    workload = [str(args.glmark2), '--off-screen', '--frame-end', 'finish', '--size', '3840x2160',
                '--data-path', str(args.data_path), '--benchmark', f'terrain:duration={args.seconds}',
                '--results-file', str(trial / 'fps.csv')]
    save_json(trial, 'start.json', {'time': now(), 'event': event, 'temperature_c': start_temperature,
                                    'power_sources': power_sources(), 'workload': workload})
    log(run, f'{name}, старт {start_temperature} °C, нагрузка {args.seconds} с. Fn+K до следующего сигнала не нажимайте.')
    samples = []
    with (trial / 'glmark2.log').open('w') as benchmark, (trial / 'gpu.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=('time_utc', 'elapsed_s', *FIELDS))
        writer.writeheader()
        with subprocess.Popen(workload, stdout=benchmark, stderr=subprocess.STDOUT,
                              env={**os.environ, **PRIME}) as proc:
            start = time.monotonic()
            target = start
            try:
                while proc.poll() is None:
                    require(time.monotonic() - start < args.seconds + 20, 'glmark2 превысил отведённое время.')
                    require_ac()
                    sample = {'time_utc': now(), 'elapsed_s': round(time.monotonic() - start, 3),
                              **query(*FIELDS)}
                    samples.append(sample)
                    writer.writerow(sample)
                    stream.flush()
                    target += 1
                    delay = max(0, target - time.monotonic())
                    if fd is None:
                        time.sleep(delay)
                    elif scans(fd, delay):
                        raise RuntimeError('Профиль сменился во время нагрузки.')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            require(proc.returncode == 0, f'glmark2 завершился с кодом {proc.returncode}.')
    with (trial / 'fps.csv').open(newline='') as stream:
        identity, result = csv.reader(stream)
    require('NVIDIA GeForce RTX 2050' in identity[4] and result[3] == 'Success', 'Нагрузка RTX 2050 не подтверждена.')
    steady = [sample for sample in samples if 7 <= sample['elapsed_s'] <= args.seconds - 3]
    require(len(steady) >= 5, 'Недостаточно данных устойчивого участка.')
    medians = {}
    for field in METRICS[:-1]:
        numbers = [float(sample[field]) for sample in steady if sample[field] not in ('N/A', '[N/A]')]
        medians[field] = statistics.median(numbers) if numbers else None
    reason_counts = {reason: {value: sum(sample[f'clocks_event_reasons.{reason}'] == value for sample in steady)
                              for value in sorted({sample[f'clocks_event_reasons.{reason}'] for sample in steady})}
                     for reason in REASONS}
    save_json(trial, 'summary.json', {'fps': int(result[1]), 'steady_samples': len(steady),
                                      'medians': medians, 'reason_counts': reason_counts})
    log(run, f'{name} завершён. {result[1]} FPS, медианная мощность {medians["power.draw"]} Вт.')


def main():
    parser = argparse.ArgumentParser(description='Серия glmark2 на штатных профилях TM2121.')
    parser.add_argument('--glmark2', type=Path, default=Path('/usr/bin/glmark2'))
    parser.add_argument('--data-path', type=Path, default=Path('/usr/share/glmark2'))
    parser.add_argument('--seconds', type=int, default=60)
    parser.add_argument('--resume', type=Path, help='Продолжить прерванную серию в той же загрузке Fedora.')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--pilot', action='store_true', help='Проба без привязки к аппаратному режиму.')
    source.add_argument('--event-fd', type=int, help='Открытый поток input_event от устройства Redmi WMI.')
    args = parser.parse_args()
    require(args.seconds >= 16, 'Для устойчивого участка нужно минимум 16 секунд.')
    require_ac()
    identity = query('name', 'pci.bus_id', 'driver_version', 'vbios_version')
    require(identity['name'] == 'NVIDIA GeForce RTX 2050', 'RTX 2050 не найдена на ожидаемом PCI BDF.')
    query(*FIELDS)
    event_path = None
    fd = args.event_fd
    if not args.pilot:
        event_node, = (BUS / 'devices' / EVENT).glob('input/input*/event*')
        event_path = Path('/dev/input') / event_node.name
        if fd is None:
            fd = os.open(event_path, os.O_RDONLY | os.O_CLOEXEC)
    config = {'boot_id': boot_id(), 'kernel': os.uname().release, 'gpu': identity,
              'event_device': str(event_path) if event_path else None,
              'glmark2_sha256': sha256(args.glmark2), 'prime': PRIME}
    try:
        reference = temperature()
        remaining = set(MODES.values())
        if args.resume:
            run = args.resume.resolve()
            require(not args.pilot and run.parent == LOGS and run.name.startswith('tm2121-rtx2050-'),
                    'Для продолжения нужен каталог аппаратной серии в logs/.')
            require(json.loads((run / 'config.json').read_text()) == config,
                    'Для продолжения должны совпадать загрузка, GPU, evdev и glmark2.')
            finished = []
            for mode in sorted(remaining):
                path = run / mode
                if path.exists():
                    require((path / 'summary.json').is_file(), f'В каталоге {path} осталась неполная проба.')
                    start_info = json.loads((path / 'start.json').read_text())
                    require(str(args.glmark2) == start_info['workload'][0]
                            and str(args.data_path) in start_info['workload']
                            and f'terrain:duration={args.seconds}' in start_info['workload'],
                            'Для продолжения нужно сохранить длительность, бинарник и каталог сцен.')
                    finished.append(start_info)
                    remaining.remove(mode)
            if finished:
                reference = min(finished, key=lambda info: info['time'])['temperature_c']
        else:
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            run = Path(tempfile.mkdtemp(prefix=f'tm2121-rtx2050-{stamp}-', dir=LOGS))
            save_json(run, 'config.json', config)
        log(run, f'Каталог результатов {run}')
        if args.pilot:
            run_trial(run, 'pilot', args, None, None, reference)
        else:
            while remaining:
                deadline = time.monotonic() + 180
                while temperature() > reference + 3:
                    require_ac()
                    require(time.monotonic() < deadline, 'GPU не остыл до стартовой температуры первой пробы +3 °C.')
                    scans(fd, 1)
                event = select_mode(fd, remaining, run)
                start = temperature()
                if start > reference + 3:
                    log(run, f'Старт {start} °C, выше контрольной точки {reference} °C. Температура записана.')
                run_trial(run, event['mode'], args, event, fd, start)
                remaining.remove(event['mode'])
        save_json(run, 'completed.json', {'time': now()})
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt) as err:
        print(f'Ошибка: {err or "прервано"}', file=sys.stderr)
        sys.exit(1)
