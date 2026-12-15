import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import profile_indicator as ui


class ModeTests(unittest.TestCase):
    def test_strict_sysfs_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'stnm'
            with patch.object(ui, 'STNM', path):
                with self.assertRaises(RuntimeError):
                    ui.read_mode()
                for value in ('0x01', '0x02', '0x03'):
                    path.write_text(value + '\n')
                    self.assertEqual(ui.read_mode(), value)
                for value in ('', '0x04', 'balanced', '0x01 0x02'):
                    path.write_text(value)
                    with self.assertRaises(RuntimeError):
                        ui.read_mode()


class TrayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest('PySide6 unavailable')
        cls.enterClassContext(patch.dict(os.environ, {
            'QT_QPA_PLATFORM': 'offscreen',
            'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/nonexistent',
        }))
        cls.app = QApplication.instance() or QApplication([])

    def create(self, demo=False):
        self.osd = self.enterContext(patch.object(ui, 'show_osd'))
        self.read = self.enterContext(patch.object(ui, 'read_mode'))
        indicator = ui.Indicator('0x01', demo)
        self.addCleanup(indicator.quit)
        self.assertFalse(indicator.tray.icon().isNull())
        self.osd.assert_not_called()
        return indicator

    def test_change_and_click(self):
        indicator = self.create()
        self.assertTrue(indicator.timer.isActive())
        self.read.side_effect = ['0x01', '0x03', '0x03', '0x02', '0x01', '0x01']
        for _ in range(5):
            indicator.refresh()
        self.assertIn('Balanced', indicator.tray.toolTip())
        indicator.activated(indicator.tray.ActivationReason.Trigger)
        self.assertEqual(self.osd.call_args_list, [
            call('battery-profile-performance', 'Turbo'),
            call('battery-profile-powersave', 'Silent'),
            call('speedometer', 'Balanced'),
            call('speedometer', 'Balanced'),
        ])

    def test_unavailable_then_recover_silently(self):
        indicator = self.create()
        self.read.side_effect = [RuntimeError('test'), RuntimeError('test'), '0x02']
        with patch('sys.stderr'):
            indicator.refresh()
            indicator.show_current()
        self.assertIn('недоступен', indicator.tray.toolTip())
        indicator.refresh()
        self.assertIn('Silent', indicator.tray.toolTip())
        self.osd.assert_not_called()

    def test_demo_menu_does_not_read_hardware(self):
        indicator = self.create(demo=True)
        self.assertFalse(indicator.timer.isActive())
        indicator.menu.actions()[2].trigger()
        self.osd.assert_called_once_with('battery-profile-performance', 'Демо · Turbo')
        self.read.assert_not_called()

    def test_plasma_message(self):
        from PySide6.QtDBus import QDBusConnection

        with patch.object(QDBusConnection, 'sessionBus') as bus:
            ui.show_osd('speedometer', 'Balanced')
        message = bus.return_value.call.call_args.args[0]
        self.assertEqual(message.service(), 'org.kde.plasmashell')
        self.assertEqual(message.path(), '/org/kde/osdService')
        self.assertEqual(message.interface(), 'org.kde.osdService')
        self.assertEqual(message.member(), 'showText')
        self.assertEqual(message.arguments(), ['speedometer', 'Balanced'])
        self.assertFalse(message.autoStartService())
