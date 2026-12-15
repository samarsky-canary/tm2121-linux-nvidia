"""Summarize idle battery readings and tray CPU time from indicator_compare.py."""
import csv
from pathlib import Path
from statistics import mean, median
import sys

from indicator_compare import PLAN, SECONDS, SKIP


def summarize(rows, intervals):
    if len(rows) != len(PLAN) * SECONDS or len(intervals) != len(PLAN):
        raise ValueError('Неполная серия.')
    blocks = []
    for i, mode in enumerate(PLAN):
        batch = rows[i * SECONDS:(i + 1) * SECONDS]
        interval = intervals[i]
        if (int(interval['block']), interval['mode']) != (i + 1, mode):
            raise ValueError('Нарушена последовательность интервалов.')
        seconds = float(interval['seconds'])
        cpu_ms = float(interval['cpu_ms'])
        reads = int(interval['reads'])
        if abs(seconds - (SECONDS - SKIP)) > 1 or cpu_ms < 0 or reads < 0:
            raise ValueError('Проверьте счётчики процесса.')
        if batch[0]['stnm'] != rows[0]['stnm'] or not batch[0]['stnm']:
            raise ValueError('Аппаратный профиль изменился.')
        for sec, row in enumerate(batch):
            if (int(row['block']), row['mode'], int(row['sec'])) != (i + 1, mode, sec):
                raise ValueError('Нарушен порядок отсчётов.')
            if row['ac'] != '0' or row['status'] != 'Discharging' or float(row['power_w']) <= 0:
                raise ValueError('Нет корректных измерений разряда.')
        kept = batch[SKIP:]
        powers = [float(r['power_w']) for r in kept]

        def states(key):
            return '|'.join(sorted({r[key] for r in kept}))

        def delta(key):
            return int(kept[-1][key]) - int(kept[0][key])

        blocks.append(dict(block=i + 1, pair=i // 2 + 1, mode=mode, stnm=batch[0]['stnm'],
                           mean_w=round(mean(powers), 5), median_w=median(powers),
                           min_w=min(powers), max_w=max(powers), reads=reads, cpu_ms=cpu_ms,
                           process_cpu_pct=round(cpu_ms / (10 * seconds), 5),
                           system_busy_pct=round(100*(1-delta('idle_ticks')/delta('total_ticks')), 3),
                           brightness=states('brightness'), gpu=states('gpu'), tuned=states('tuned')))
    return blocks


def paired_deltas(blocks):
    for offset in range(0, len(blocks), 2):
        pair = {b['mode']: b for b in blocks[offset:offset+2]}
        yield round(pair['events']['mean_w'] - pair['poll']['mean_w'], 5)


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    with (folder / 'samples.csv').open() as samples, (folder / 'intervals.csv').open() as intervals:
        blocks = summarize(list(csv.DictReader(samples)), list(csv.DictReader(intervals)))
    writer = csv.DictWriter(sys.stdout, fieldnames=blocks[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(blocks)
    print('events - poll, W:', *paired_deltas(blocks), file=sys.stderr)
