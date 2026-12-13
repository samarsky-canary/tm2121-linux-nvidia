from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from indicator_summary import summarize


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(block=i+1, active=active, sec=sec, stnm='0x01' if sec in (0,44) else '',
                 state='S' if active else 'T', ac='0', status='Discharging',
                 power_w=100 if sec < 5 else 10, idle_ticks=sec*90, total_ticks=sec*100,
                 process_s=sec*active*.001, monotonic_s=sec, brightness='200',
                 gpu='suspended', tuned='balanced-battery')
            for i, active in enumerate((1,0,0,1,0,1,1,0)) for sec in range(45)]

    def test_skip_transition_and_flag_dimming(self):
        self.rows[19]['brightness'] = '61'
        a, b, *_ = summarize(self.rows)
        self.assertEqual(a['mean_w'], 10)
        self.assertEqual(a['brightness'], '200|61')
        self.assertEqual(a['system_busy_pct'], 10)
        self.assertEqual(a['process_cpu_pct'], .1)
        self.assertEqual(b['process_cpu_pct'], 0)

    def test_incomplete_or_invalid_pairs(self):
        with self.assertRaises(ValueError):
            summarize(self.rows[1:])
        for key, value in [('stnm','0x02'), ('ac','1'), ('state','T'), ('power_w',0)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(self.rows[:44] + [dict(self.rows[44], **{key:value})] + self.rows[45:])
