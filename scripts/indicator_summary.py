#!/usr/bin/env python3
"""Summarize paired battery discharge samples from indicator_power.py."""
import csv
from pathlib import Path
from statistics import mean, median
import sys


def summarize(rows):
    if len(rows) != 360:
        raise ValueError('Ожидалось 360 отсчётов.')
    blocks = []
    for i, active in enumerate((1,0,0,1,0,1,1,0)):
        batch = rows[45*i:45*(i+1)]
        for n, r in enumerate(batch):
            if (int(r['block']), int(r['active']), int(r['sec'])) != (i+1, active, n):
                raise ValueError('Нарушена последовательность измерений.')
            if r['ac'] != '0' or r['status'] != 'Discharging' or float(r['power_w']) <= 0:
                raise ValueError('Отсутствует измерение разряда.')
            if n and (r['state'] == 'T') == bool(active):
                raise ValueError('Состояние процесса не соответствует плану.')
            if n in (0, 44) and r['stnm'] != rows[0]['stnm']:
                raise ValueError('Смена или потеря STNM.')
        # Drop the first five seconds of every block, including repeated states.
        part = batch[5:]
        powers = [float(r['power_w']) for r in part]

        def delta(field):
            return float(part[-1][field]) - float(part[0][field])

        def states(field):
            return '|'.join(sorted({r[field] for r in part}))

        blocks.append(dict(block=i+1, active=active, stnm=batch[0]['stnm'],
                           mean_w=round(mean(powers), 5), median_w=round(median(powers), 5),
                           min_w=min(powers), max_w=max(powers),
                           process_cpu_pct=round(100*delta('process_s')/delta('monotonic_s'), 4),
                           system_busy_pct=round(100*(1-delta('idle_ticks')/delta('total_ticks')), 3),
                           brightness=states('brightness'), gpu=states('gpu'), tuned=states('tuned')))
    return blocks


if __name__ == '__main__':
    with Path(sys.argv[1]).open() as source:
        blocks = summarize(list(csv.DictReader(source)))
    writer = csv.DictWriter(sys.stdout, fieldnames=blocks[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(blocks)
