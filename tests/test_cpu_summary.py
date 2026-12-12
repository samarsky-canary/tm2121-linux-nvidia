from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from cpu_summary import intervals, limit_changes, parse_meter


class IntervalTests(unittest.TestCase):
    def setUp(self):
        self.lines = ['cpu0: Guessing tjMax 100 C', 'Time_Of_Day_Seconds Busy% Bzy_MHz CoreThr PkgWatt']
        self.lines.extend(f'{n} 99 2300 0 20.0' for n in range(188))

    def test_partial_first_and_last_are_excluded(self):
        data = intervals(parse_meter(self.lines), 1.25, 180)
        self.assertEqual(len(data), 179)
        self.assertEqual(data[0]['from_s'], .75)
        self.assertEqual(data[-1]['to_s'], 179.75)
        self.assertEqual(data[0]['package_w'], 20)

    def test_timestamp_gap_invalidates_measurement(self):
        self.lines[50] = '48.95 99 2000 0 25'
        with self.assertRaises(ValueError):
            intervals(parse_meter(self.lines), 1.25, 180)

    def test_missing_interval_or_power_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_meter(self.lines[:-1])
        self.lines[4] = '2 99 2300 0'
        with self.assertRaises(ValueError):
            parse_meter(self.lines)

    def test_limit_log_retains_window_changes_but_ignores_temperature(self):
        samples = [dict(mode='Silent', elapsed_s=i, package_c=45 + i,
                        mmio_pl1_w=18 if i < 3 else 15, mmio_pl1_window_s=t)
                   for i, t in enumerate([56, 56, 28, 28, 28])]
        self.assertEqual([r['elapsed_s'] for r in limit_changes(samples)], [0, 2, 3])
