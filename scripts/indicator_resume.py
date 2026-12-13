#!/usr/bin/env python3
"""Read-only observation of a manually initiated suspend and tray recovery."""
import argparse
import csv
from pathlib import Path
import time
import dbus

from profile_indicator import read_mode
from tm2121 import now

STATS = Path('/sys/power/suspend_stats')


def observe(bus_name, output):
    bus = dbus.SessionBus()
    tray = dbus.Interface(bus.get_object(bus_name, '/StatusNotifierItem', introspect=False),
                          'org.freedesktop.DBus.Properties')
    daemon = bus.get_object('org.freedesktop.DBus', '/org/freedesktop/DBus', introspect=False)
    pid = int(dbus.Interface(daemon, 'org.freedesktop.DBus').GetConnectionUnixProcessID(bus_name))
    origin = time.monotonic()
    initial_offset = time.clock_gettime(time.CLOCK_BOOTTIME) - origin
    resume = None
    last = None
    with output.open('x') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['utc', 'awake_s', 'suspend_s', 'success', 'fail', 'stnm', 'tray', 'icon', 'pid'])
        while time.monotonic() - origin < 240:
            t = time.monotonic()
            gap = time.clock_gettime(time.CLOCK_BOOTTIME) - t - initial_offset
            if resume is None and gap > 1:
                resume = t
            try:
                code = read_mode()
            except RuntimeError:
                code = 'unavailable'
            try:
                tip = tray.Get('org.kde.StatusNotifierItem', 'ToolTip', timeout=1)
                label, icon = str(tip[2]), str(tip[0])
                if not label.startswith('Xiaomi Book Pro 16 · '):
                    raise ValueError('Указан другой значок.')
            except dbus.DBusException:
                label = icon = 'unavailable'
            state = [int((STATS / k).read_text()) for k in ('success', 'fail')] + [code, label, icon]
            row = [now(), round(t-origin, 3), round(gap, 3), *state, pid]
            writer.writerow(row)
            stream.flush()
            if state != last:
                print(row, flush=True)
                last = state
            if resume is not None and t-resume >= 90:
                return
            time.sleep(.5)
    if resume is None:
        raise RuntimeError('Сон не обнаружен.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bus_name')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    observe(args.bus_name, args.output)
