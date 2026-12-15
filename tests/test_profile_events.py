import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
try:
    from PySide6.QtWidgets import QApplication
    import profile_events as events
except ImportError as exc:
    raise unittest.SkipTest('PySide6 unavailable') from exc
import profile_indicator as ui


def attr(kind, data):
    return struct.pack('=HH', 4 + len(data), kind) + data + bytes(-len(data) % 4)


def message(family, attrs):
    return struct.pack('=IHHII', len(attrs) + 20, family, 0, 0, 0) + b'\x01\x01\0\0' + attrs


def event(category=b'wmi', bus=b'PNP0C14:00', notify=32):
    return message(42, attr(1, struct.pack('=20s15sxII', category, bus, notify, 0)))


class ProtocolTests(unittest.TestCase):
    def test_dynamic_family_and_group(self):
        group = attr(1, b'acpi_mc_group\0') + attr(2, struct.pack('=I', 51))
        reply = message(16, attr(1, struct.pack('=H', 42)) +
                        attr(2, b'acpi_event\0') + attr(7, attr(1, group)))
        self.assertEqual(events.resolve(reply), (42, 51))
        with self.assertRaises(ValueError):
            events.resolve(reply.replace(b'acpi_mc_group', b'other_mcgroup'))

    def test_mifs_by_uid_and_guid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = root / 'PNP0C14:04'
            node = device / 'physical_node/wmi_bus/bus' / (events.EVENT_GUID + '-0')
            node.mkdir(parents=True)
            (node / 'notify_id').write_text('20\n')
            (device / 'uid').write_text('MIFS\n')
            self.assertEqual(events.mifs_bus(root), b'PNP0C14:04')
            (device / 'uid').write_text('HQWI')
            with self.assertRaises(ValueError):
                events.mifs_bus(root)

    def test_filters_and_lengths(self):
        data = (event(bus=b'PNP0C14:01') + event(notify=0x16) + event(b'button') +
                event() + event(b'ac_adapter', b'ADP1', 0x80))
        self.assertEqual(list(events.hints(data, 42, b'PNP0C14:00')), ['wmi', 'power'])
        self.assertFalse(list(events.hints(data, 43, b'PNP0C14:00')))
        for packet in [event()[:-1], bytes(16), message(42, bytes(4))]:
            with self.assertRaises(ValueError):
                list(events.hints(packet, 42, b'PNP0C14:00'))


class MonitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch.dict(os.environ, {
            'QT_QPA_PLATFORM': 'offscreen', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent'}))
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.read = self.enterContext(patch.object(ui, 'read_mode', return_value='0x01'))
        self.osd = self.enterContext(patch.object(ui, 'show_osd'))
        self.enterContext(patch('sys.stderr'))
        self.indicator = ui.Indicator('0x01', False)
        self.addCleanup(self.indicator.quit)
        rx, self.tx = os.pipe()
        os.set_blocking(rx, False)
        self.addCleanup(os.close, self.tx)
        self.addCleanup(os.close, rx)
        self.sock = Mock()
        self.sock.fileno.return_value = rx
        self.sock.recvfrom.side_effect = lambda size: (os.read(rx, size), (0, 1))
        self.subscribe = self.enterContext(patch.object(events, 'subscribe',
            return_value=(self.sock, 42, b'PNP0C14:00')))
        self.system = self.enterContext(patch.object(events, 'QDBusConnection')).systemBus()

    def start(self):
        self.monitor = events.EventMonitor(self.indicator)
        self.addCleanup(self.monitor.close)

    def test_qt_wakeup_and_osd(self):
        self.start()
        self.assertFalse(self.indicator.timer.isActive())
        self.assertTrue(self.monitor.watchdog.isActive())
        self.assertEqual(self.monitor.watchdog.interval(), 30000)
        self.read.reset_mock()
        os.write(self.tx, event(notify=0x16))
        self.app.processEvents()
        self.read.assert_not_called()
        os.write(self.tx, event())
        self.app.processEvents()
        self.osd.assert_not_called()
        self.read.return_value = '0x03'
        os.write(self.tx, event())
        os.write(self.tx, event())
        self.app.processEvents()
        self.assertEqual(self.read.call_count, 2)
        self.osd.assert_called_once_with('battery-profile-performance', 'Turbo')
        self.monitor.close()
        self.assertFalse(self.monitor.watchdog.isActive())
        self.sock.close.assert_called_once()

    def test_power_and_resume(self):
        self.start()
        self.read.reset_mock()
        self.monitor.sleepChanged(True)
        self.read.assert_not_called()
        self.monitor.sleepChanged(False)
        self.read.assert_called_once()
        self.assertTrue(self.monitor.retry.isActive())
        self.monitor.retry.stop()
        os.write(self.tx, event(b'ac_adapter'))
        self.app.processEvents()
        self.assertTrue(self.monitor.retry.isActive())
        self.osd.assert_not_called()

    def test_overflow_and_untrusted_sender(self):
        self.start()
        self.read.reset_mock()
        self.sock.recvfrom.side_effect = [(event(), (99, 0)), BlockingIOError(), OSError('overflow')]
        self.monitor.receive()
        self.read.assert_not_called()
        self.monitor.receive()
        self.assertTrue(self.indicator.timer.isActive())
        self.assertEqual(self.indicator.timer.interval(), 500)
        self.assertIsNone(self.monitor.sock)

    def test_watchdog_detects_missed_change(self):
        self.start()
        self.read.return_value = '0x02'
        self.monitor.check()
        self.assertTrue(self.indicator.timer.isActive())
        self.assertFalse(self.monitor.watchdog.isActive())
        self.osd.assert_called_once_with('battery-profile-powersave', 'Silent')

    def test_failed_read_on_resume(self):
        self.start()
        self.read.side_effect = RuntimeError('unavailable')
        self.monitor.sleepChanged(False)
        self.assertTrue(self.indicator.timer.isActive())
        self.assertFalse(self.monitor.retry.isActive())
        self.assertIsNone(self.monitor.sock)
        self.osd.assert_not_called()

    def test_no_netlink(self):
        self.subscribe.side_effect = PermissionError()
        self.start()
        self.assertTrue(self.indicator.timer.isActive())
        self.assertFalse(self.monitor.watchdog.isActive())

    def test_no_logind(self):
        self.system.connect.return_value = False
        self.start()
        self.assertTrue(self.indicator.timer.isActive())
        self.sock.close.assert_called_once()
