#!/usr/bin/env python3
import argparse
import heapq
import json
import os
import select
import signal
import struct
import time
from pathlib import Path

from tm2121 import BUS, EVENT, SYS, boot_id, now, require


PROFILE = SYS / 'kernel/tm2121_funr'
HQWI = BUS / 'devices/657B6048-310C-4A90-A211-10A17922A0AF-12'
AC = SYS / 'class/power_supply/ADP1/online'
RAPL = SYS / 'class/powercap/intel-rapl-mmio:0'
INPUT_EVENT = struct.Struct('@llHHi')
MODES = {0x00011601: 1, 0x00021601: 2, 0x00031601: 3}
SETTLE_DELAYS = (0, 0.1, 0.5, 2)
COMPARISON_DELAYS = (*SETTLE_DELAYS, 5, 15)


def read_field(path):
    try:
        return path.read_text().strip()
    except OSError as err:
        return {'errno': err.errno, 'error': err.strerror}


def snapshot(label):
    result = {'time_utc': now(), 'boot_id': boot_id(), 'label': label,
              'boottime_ns': time.clock_gettime_ns(time.CLOCK_BOOTTIME),
              'stnm': read_field(PROFILE / 'stnm'), 'mite': read_field(PROFILE / 'mite'),
              'adp1_online': read_field(AC),
              'rapl_mmio_uw': {key: read_field(RAPL / f'constraint_{n}_power_limit_uw')
                               for n, key in enumerate(('pl1', 'pl2', 'pl4'))}}
    if (HQWI / 'ecav').exists():
        result['ecav'] = read_field(HQWI / 'ecav')
    return result


def scans(data):
    require(data and len(data) % INPUT_EVENT.size == 0, 'Поток evdev закрыт или содержит неполную запись.')
    events = []
    for sec, usec, kind, code, value in INPUT_EVENT.iter_unpack(data):
        require((kind, code) != (0, 3), 'Потеря событий evdev (SYN_DROPPED).')
        if (kind, code) == (4, 4) and value in MODES:
            events.append({'scan': f'0x{value:08x}', 'expected_stnm': f'0x{MODES[value]:02x}',
                           'evdev_s': sec, 'evdev_us': usec, 'received_utc': now()})
    return events


def input_device():
    paths = list((BUS / 'devices' / EVENT / 'input').glob('input*/event*'))
    require(len(paths) == 1, 'Устройство Redmi WMI не определено однозначно.')
    return Path('/dev/input') / paths[0].name


def emit(record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def series(label):
    start = time.monotonic()
    for delay in COMPARISON_DELAYS:
        time.sleep(max(0, start + delay - time.monotonic()))
        emit({**snapshot(label), 'nominal_delay_s': delay,
              'elapsed_s': round(time.monotonic() - start, 4)})


def events(seconds, fd, poll=False):
    require(seconds > 0, 'Длительность записи должна быть положительной.')
    require((PROFILE / 'stnm').is_file(), 'Сначала загрузите согласованный модуль FUNR.')
    until = time.clock_gettime(time.CLOCK_BOOTTIME) + seconds
    pending = []
    sequence = 0
    start = snapshot('start')
    last_ac = start['adp1_online']
    last_sleep_offset = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    next_sample = time.monotonic()
    emit({**start, 'event_device': str(input_device())})
    while time.clock_gettime(time.CLOCK_BOOTTIME) < until:
        if select.select([fd], [], [], 0.1)[0]:
            for event in scans(os.read(fd, INPUT_EVENT.size * 32)):
                sequence += 1
                received = time.monotonic()
                emit({'label': 'fnk', 'sequence': sequence, **event})
                for delay in SETTLE_DELAYS:
                    heapq.heappush(pending, (received + delay, sequence, delay, event))
        while pending and pending[0][0] <= time.monotonic():
            target, seq, delay, event = heapq.heappop(pending)
            emit({**snapshot('fnk-sample'), **event, 'sequence': seq,
                  'nominal_delay_s': delay, 'elapsed_s': round(time.monotonic() - target + delay, 4)})
        if poll and time.monotonic() >= next_sample:
            next_sample = time.monotonic() + 0.1
            emit(snapshot('poll'))
        ac = read_field(AC)
        if ac != last_ac:
            emit({**snapshot('adapter'), 'previous_adp1_online': last_ac})
            last_ac = ac
        sleep_offset = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
        if sleep_offset - last_sleep_offset > 0.5:
            emit({**snapshot('resume'), 'suspended_s': round(sleep_offset - last_sleep_offset, 3)})
            last_sleep_offset = sleep_offset
    emit(snapshot('end'))


def main():
    parser = argparse.ArgumentParser(description='Снимки FUNR, MITE, ADP1 и RAPL MMIO на TM2121.')
    parser.add_argument('--label', default='snapshot')
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument('--events', type=int, metavar='SECONDS')
    operation.add_argument('--series', action='store_true', help='Шесть отсчётов за 15 секунд.')
    parser.add_argument('--event-fd', type=int, help='Открытый поток input_event от устройства Redmi WMI.')
    parser.add_argument('--poll', action='store_true', help='Дополнительные снимки около 10 раз в секунду при --events.')
    args = parser.parse_args()
    if args.events is None:
        require(args.event_fd is None, '--event-fd применяется вместе с --events.')
        require(not args.poll, '--poll применяется вместе с --events.')
        if args.series:
            series(args.label)
        else:
            emit(snapshot(args.label))
        return
    fd = args.event_fd if args.event_fd is not None else os.open(input_device(), os.O_RDONLY | os.O_CLOEXEC)
    try:
        events(args.events, fd, args.poll)
    finally:
        os.close(fd)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except KeyboardInterrupt:
        emit(snapshot('stopped'))
    except (OSError, RuntimeError, ValueError) as err:
        raise SystemExit(f'Ошибка: {err}') from err
