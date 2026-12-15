from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from indicator_compare_summary import paired_deltas, summarize


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        modes = ['poll', 'events', 'events', 'poll', 'events', 'poll', 'poll', 'events']
        self.samples = []
        self.intervals = []
        for i, mode in enumerate(modes, 1):
            self.intervals.append(dict(block=i, mode=mode, cpu_ms=48, seconds=48, reads=1))
            for sec in range(60):
                self.samples.append(dict(block=i, mode=mode, sec=sec, ac='0',
                                         status='Discharging', stnm='0x01' if not sec else '',
                                         power_w=99 if sec < 12 else 5 + i,
                                         idle_ticks=90*sec, total_ticks=100*sec,
                                         gpu='suspended', brightness='181', tuned='balanced-battery'))

    def test_intervals_and_pair_direction(self):
        blocks = summarize(self.samples, self.intervals)
        self.assertEqual(list(paired_deltas(blocks)), [1, -1, -1, 1])
        self.assertEqual(blocks[0]['mean_w'], 6)
        self.assertEqual(blocks[0]['process_cpu_pct'], .1)
        self.assertEqual(blocks[-1]['system_busy_pct'], 10)

    def test_confounds_are_visible(self):
        self.samples[12].update(gpu='active', brightness='102')
        block = summarize(self.samples, self.intervals)[0]
        self.assertEqual(block['gpu'], 'active|suspended')
        self.assertEqual(block['brightness'], '102|181')

    def test_invalid_series(self):
        for rows, stats in [(self.samples[1:], self.intervals),
                            (self.samples, self.intervals[:-1]),
                            (self.samples, [dict(self.intervals[0], mode='events')] + self.intervals[1:])]:
            with self.assertRaises(ValueError):
                summarize(rows, stats)
        for key, value in [('stnm','0x02'), ('ac','1'), ('power_w',0), ('sec',5)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(self.samples[:60] + [dict(self.samples[60], **{key:value})] +
                          self.samples[61:], self.intervals)
