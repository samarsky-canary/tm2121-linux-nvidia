import importlib.util
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('funr_profiles', ROOT / 'scripts/funr-profiles.py')
profiles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profiles)


class ProfileCaptureTests(unittest.TestCase):
    def event(self, kind, code, value):
        return profiles.INPUT_EVENT.pack(123, 456, kind, code, value)

    def test_scans_require_known_msc_scan_value(self):
        data = (self.event(1, 0x2bd, 1) + self.event(4, 4, 0x00041601)
                + self.event(4, 4, 0x00021601) + self.event(4, 4, 0x00011601)
                + self.event(4, 4, 0x00031601))
        parsed = profiles.scans(data)
        self.assertEqual([x['expected_stnm'] for x in parsed], ['0x02', '0x01', '0x03'])
        self.assertEqual((parsed[0]['evdev_s'], parsed[0]['evdev_us']), (123, 456))

    def test_rejects_lost_events(self):
        with self.assertRaisesRegex(RuntimeError, 'SYN_DROPPED'):
            profiles.scans(self.event(4, 4, 0x00021601) + self.event(0, 3, 0))

    def test_rejects_closed_or_truncated_stream(self):
        for data in (b'', self.event(4, 4, 0x00021601)[:-1]):
            with self.subTest(data=data), self.assertRaises(RuntimeError):
                profiles.scans(data)

    def test_read_keeps_errors_distinct_from_valid_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'mite'
            self.assertEqual(profiles.read_field(path)['errno'], 2)
            path.write_text('0x00\n')
            self.assertEqual(profiles.read_field(path), '0x00')

    def test_comparison_series_records_early_and_settled_points(self):
        with patch.object(profiles, 'snapshot', return_value={'stnm': '0x01'}), \
             patch.object(profiles.time, 'sleep'), patch.object(profiles, 'emit') as emit:
            profiles.series('set')
        delays = [call.args[0]['nominal_delay_s'] for call in emit.call_args_list]
        self.assertEqual(delays, [0, 0.1, 0.5, 2, 5, 15])


class FirmwareFixtureTests(unittest.TestCase):
    def test_board_checks_match_reviewed_table_fixtures(self):
        source = (ROOT / 'driver/tm2121-profile.h').read_text()
        for name in ('dsdt', 'ssdt12'):
            with self.subTest(name=name):
                data = (ROOT / 'acpi' / f'{name}.dat').read_bytes()
                self.assertIn(str(len(data)), source)
                self.assertIn(f'0x{zlib.crc32(data):08x}U', source)
                self.assertEqual(int.from_bytes(data[4:8], 'little'), len(data))
