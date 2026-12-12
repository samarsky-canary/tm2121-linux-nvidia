from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from graphics_summary import cpu_fields, gpu_fields, validate


class GraphicsSeriesTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(kind='gpu', mode='Turbo', stnm='0x03', elapsed_s=i,
                          ac='1', tuned='balanced', epp='balance_performance') for i in range(180)]

    def test_require_complete_stable_measurements(self):
        validate(self.rows, 'gpu', 'Turbo')
        with self.assertRaises(ValueError):
            validate(self.rows[:-1], 'gpu', 'Turbo')
        for field, value in [('kind', 'mixed'), ('elapsed_s', 181), ('ac', '0'),
                             ('stnm', '0x02'), ('tuned', 'powersave')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate([dict(self.rows[0], **{field:value}), *self.rows[1:]], 'gpu', 'Turbo')

    def test_cpu_averages_use_only_complete_intervals(self):
        data = [dict(from_s=x, to_s=x + 1, package_w=x, bzy_mhz=2100, busy_pct=98, core_thr=0)
                for x in (6.2, 7.2, 8.2, 9.2)]
        result = cpu_fields(data, 7, 10)
        self.assertAlmostEqual(result['cpu_mean_w'], 7.7)
        self.assertEqual(result['cpu_covered_s'], 2)
        self.assertIsNone(cpu_fields([], 7, 10)['cpu_mean_w'])

    def test_missing_reason_is_not_zero(self):
        sample = dict.fromkeys(('power.draw', 'utilization.gpu', 'clocks.current.graphics',
                                'clocks.current.memory', 'temperature.gpu', 'package_c',
                                'enforced.power.limit', 'mmio_pl1_w', 'mmio_pl2_w'), '30')
        for k in ('gpu_idle', 'sw_power_cap', 'reliability', 'hw_thermal_slowdown', 'sw_thermal_slowdown',
                  'hw_slowdown', 'hw_power_brake_slowdown', 'board_limit'):
            sample['clocks_event_reasons.' + k] = 'Not Active'
        sample['clocks_event_reasons.reliability'] = 'N/A'
        sample['clocks_event_reasons.sw_power_cap'] = 'Active'
        result = gpu_fields([sample])
        self.assertEqual(result['sw_power_cap_n'], 1)
        self.assertEqual(result['board_limit_n'], 0)
        self.assertIsNone(result['reliability_n'])
