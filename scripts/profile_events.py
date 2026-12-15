"""Experimental, unprivileged ACPI event source for the TM2121 indicator."""
from pathlib import Path
import argparse
import select
import socket
import struct
import sys
import time

from PySide6.QtCore import QObject, QSocketNotifier, QTimer, SLOT, Slot
from PySide6.QtDBus import QDBusConnection

EVENT_GUID = '46C93E13-EE9B-4262-8488-563BCA757FEF'
POLL_MS = 500
WATCHDOG_MS = 30_000

# Linux UAPI linux/{netlink,genetlink}.h and drivers/acpi/event.c.
NETLINK_GENERIC = 16
SOL_NETLINK = 270
NETLINK_ADD_MEMBERSHIP = 1
GENL_ID_CTRL = 16
CTRL_CMD_GETFAMILY = 3
CTRL_ATTR_FAMILY_ID = 1
CTRL_ATTR_FAMILY_NAME = 2
CTRL_ATTR_MCAST_GROUPS = 7
FAMILY = b'acpi_event\0'
GROUP = b'acpi_mc_group\0'
NL = struct.Struct('=IHHII')
ATTR = struct.Struct('=HH')
ACPI = struct.Struct('=20s15sxII')


def mifs_bus(root=Path('/sys/bus/acpi/devices')):
    for device in root.glob('PNP0C14:*'):
        uid = device / 'uid'
        if not uid.exists() or uid.read_text().strip() != 'MIFS':
            continue
        for event in device.glob(f'physical_node*/wmi_bus/*/{EVENT_GUID}-*'):
            if int((event / 'notify_id').read_text(), 16) == 0x20:
                return device.name.encode('ascii')
    raise ValueError('Не найдено событие MIFS 0x20')


def records(buf, header):
    """Walk aligned nlmsghdr or nlattr records, rejecting truncated lengths."""
    pos = 0
    while pos < len(buf):
        if len(buf) - pos < header.size:
            raise ValueError('Короткий заголовок Netlink')
        size, kind, *_ = header.unpack_from(buf, pos)
        if size < header.size or pos + size > len(buf):
            raise ValueError('Некорректная длина Netlink')
        yield kind, buf[pos + header.size:pos + size]
        pos += (size + 3) & ~3


def resolve(reply):
    for kind, data in records(reply, NL):
        if kind != GENL_ID_CTRL or data[:1] != b'\x01':  # CTRL_CMD_NEWFAMILY
            continue
        attrs = dict(records(data[4:], ATTR))
        if attrs.get(CTRL_ATTR_FAMILY_NAME) != FAMILY:
            continue
        for _, group in records(attrs.get(CTRL_ATTR_MCAST_GROUPS, b''), ATTR):
            fields = dict(records(group, ATTR))
            if fields.get(1) == GROUP:
                family, = struct.unpack('=H', attrs.get(CTRL_ATTR_FAMILY_ID, b''))
                membership, = struct.unpack('=I', fields.get(2, b''))
                return family, membership
    raise ValueError('Группа ACPI Netlink недоступна')


def subscribe():
    bus = mifs_bus()
    sock = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_GENERIC)
    try:
        sock.bind((0, 0))
        sock.settimeout(1)
        attr = ATTR.pack(ATTR.size + len(FAMILY), CTRL_ATTR_FAMILY_NAME) + FAMILY
        body = bytes([CTRL_CMD_GETFAMILY, 1, 0, 0]) + attr.ljust((len(attr) + 3) & ~3, b'\0')
        sock.sendto(NL.pack(NL.size + len(body), GENL_ID_CTRL, 1, 1, 0) + body, (0, 0))
        reply, sender = sock.recvfrom(65536)
        if sender[0] != 0:
            raise ValueError('Ответ не от ядра')
        family, group = resolve(reply)
        sock.setsockopt(SOL_NETLINK, NETLINK_ADD_MEMBERSHIP, group)
        sock.setblocking(False)
        return sock, family, bus
    except Exception:
        sock.close()
        raise


def hints(packet, family, bus):
    for kind, data in records(packet, NL):
        if kind != family or data[:2] != b'\x01\x01':
            continue
        for tag, payload in records(data[4:], ATTR):
            if tag != 1:
                continue
            category, source, event, _ = ACPI.unpack(payload)
            category = category.partition(b'\0')[0]
            if category == b'wmi' and source.partition(b'\0')[0] == bus and event == 0x20:
                yield 'wmi'
            elif category == b'ac_adapter':
                yield 'power'


SLEEP_SIGNAL = ('org.freedesktop.login1', '/org/freedesktop/login1',
                'org.freedesktop.login1.Manager', 'PrepareForSleep')


class EventMonitor(QObject):
    def __init__(self, indicator):
        super().__init__()
        self.indicator = indicator
        self.sock = self.notifier = self.system = None
        self.watchdog = QTimer(self)
        self.watchdog.timeout.connect(self.check)
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.refresh)
        try:
            self.sock, self.family, self.bus = subscribe()
        except (OSError, ValueError, struct.error) as error:
            self.fallback(error)
            return
        self.notifier = QSocketNotifier(self.sock.fileno(), QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.receive)
        self.system = QDBusConnection.systemBus()
        if not self.system.connect(*SLEEP_SIGNAL, self, SLOT('sleepChanged(bool)')):
            self.system = None
            self.fallback('Нет сигнала пробуждения от logind')
            return
        # Close the gap between the initial STNM read and joining the group.
        self.indicator.timer.stop()
        if not self.refresh():
            return
        self.watchdog.start(WATCHDOG_MS)
        print(f'MIFS {self.bus.decode()} · Netlink 0x20 · сверка каждые 30 с', file=sys.stderr)

    def refresh(self):
        self.indicator.refresh()
        if self.indicator.code is None:
            self.fallback('Ошибка чтения STNM')
            return False
        return True

    def check(self):
        previous = self.indicator.code
        if self.refresh() and self.indicator.code != previous:
            self.fallback('Контрольное чтение обнаружило пропущенное изменение')

    @Slot(bool)
    def sleepChanged(self, sleeping):
        if not sleeping and self.sock is not None and self.refresh():
            self.retry.start(1000)

    @Slot()
    def receive(self):
        pending = set()
        try:
            for _ in range(32):
                try:
                    packet, sender = self.sock.recvfrom(65536)
                except BlockingIOError:
                    break
                if sender[0] == 0:
                    pending.update(hints(packet, self.family, self.bus))
        except (OSError, ValueError, struct.error) as error:
            self.fallback(error)
            return
        if pending and self.refresh() and 'power' in pending:
            self.retry.start(1000)

    def fallback(self, error):
        self.close()
        print(f'{error}. Возврат к опросу каждые 500 мс.', file=sys.stderr)
        self.indicator.timer.start(POLL_MS)

    def close(self):
        self.watchdog.stop()
        self.retry.stop()
        if self.system is not None:
            self.system.disconnect(*SLEEP_SIGNAL, self, SLOT('sleepChanged(bool)'))
            self.system = None
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier = None
        if self.sock is not None:
            self.sock.close()
            self.sock = None


def probe(watch):
    sock, family, source = subscribe()
    with sock:
        print(f'{source.decode()} · подписка acpi_event/acpi_mc_group доступна', flush=True)
        if not watch:
            return
        start = time.monotonic()
        while (remaining := 30 - (time.monotonic() - start)) > 0:
            if not select.select([sock], [], [], remaining)[0]:
                break
            packet, sender = sock.recvfrom(65536)
            if sender[0] == 0:
                for hint in hints(packet, family, source):
                    print(f'{time.monotonic() - start:.3f} с · {hint}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Проверка Netlink без чтения FUNR и запуска трея')
    parser.add_argument('--watch', action='store_true', help='30 секунд показывать сигналы WMI и питания')
    try:
        probe(parser.parse_args().watch)
    except (OSError, ValueError, struct.error) as error:
        sys.exit(f'Подписка недоступна: {error}')
