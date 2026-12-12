#!/usr/bin/env python3
import json
import os
import time

from tm2121 import BUS, SYS, boot_id, now, read, require


DEVICE = BUS / 'devices/657B6048-310C-4A90-A211-10A17922A0AF-12'


def stamp(label, **fields):
    print(json.dumps({'label': label, 'time_utc': now(), 'boot_id': boot_id(),
                      'boottime_ns': time.clock_gettime_ns(time.CLOCK_BOOTTIME),
                      **fields}), flush=True)


def main():
    require(os.geteuid() == 0, 'Для разрешённой записи нужен root.')
    require((DEVICE / 'driver').resolve(strict=True).name == 'tm2121-hqwi',
            'HQWI не привязан к экспериментальному драйверу.')
    require(read(DEVICE / 'instance_count') == '1', 'Ожидался один инстанс HQWI.')
    require(read(SYS / 'kernel/tm2121_funr/stnm') == '0x02', 'Исходный режим должен быть Silent.')
    require(read(DEVICE / 'ecav') == '0x01', 'ECAV должен быть равен 1.')
    require(read(SYS / 'class/power_supply/ADP1/online') == '1', 'Штатный адаптер должен быть подключён.')
    fd = os.open(DEVICE / 'set_mode', os.O_WRONLY | os.O_CLOEXEC)
    try:
        stamp('before-write', source='0x02', target='0x01')
        try:
            count = os.write(fd, b'1\n')
        except OSError as err:
            stamp('after-write', errno=err.errno, error=err.strerror)
            return 1
        stamp('after-write', bytes_written=count)
        return int(count != 2)
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError) as err:
        raise SystemExit(f'Ошибка подготовки SET: {err}') from err
