#!/usr/bin/env python3
"""Build a portable CSV dataset from completed cpu_sustained trials."""
import argparse
import csv
import json
from pathlib import Path
import re
from statistics import fmean

from profile_indicator import MODES


def check(ok, error):
    if not ok:
        raise ValueError(error)


def parse_meter(lines):
    columns = ['Time_Of_Day_Seconds', 'Busy%', 'Bzy_MHz', 'CoreThr', 'PkgWatt']
    found = False
    rows = []
    for line in lines:
        fields = line.split()
        if fields == columns:
            found = True
        elif found and fields:
            check(len(fields) == len(columns), f'Некорректная строка turbostat {line}')
            rows.append(tuple(map(float, fields)))
    check(len(rows) == 188, f'Получено {len(rows)} из 188 интервалов turbostat')
    return rows


def intervals(meter, start, duration):
    result = []
    for previous, current in zip(meter, meter[1:]):
        t0, t1 = previous[0] - start, current[0] - start
        check(0.75 < t1 - t0 < 1.25, 'Разрыв времени turbostat')
        if t0 >= 0 and t1 <= duration:
            result.append(dict(from_s=round(t0, 6), to_s=round(t1, 6),
                               busy_pct=current[1], bzy_mhz=current[2],
                               core_thr=current[3], package_w=current[4]))
    check(result and result[0]['from_s'] < 1.25 and duration - result[-1]['to_s'] < 1.25,
          'Неполное покрытие нагрузки')
    return result


def summarize(run, name):
    def metadata(file):
        return json.loads((run / file).read_text())

    pre, start, end = [metadata(f'{key}.json') for key in ('preflight', 'start', 'end')]
    check(pre['profile'] == name and '180s' in pre['load'], 'Неверный профиль или длительность')
    stress = (run / 'stress-ng.log').read_text()
    match = re.search(r'metrc:.*?\]\s+cpu\s+(\d+)\s+([\d.]+)\s+[\d.]+\s+[\d.]+\s+([\d.]+)', stress)
    check(match and 'successful run completed' in stress and 'passed: 16: cpu (16)' in stress,
          'Нагрузка не подтверждена')
    ops, duration, throughput = map(float, match.groups())
    check(179.9 <= duration <= 181, 'Длительность за пределами допуска')
    with (run / 'samples.csv').open() as stream:
        samples = [s for s in csv.DictReader(stream) if float(s['elapsed_s']) < 180]
    check(len(samples) == 180, 'Неполная серия sysfs')
    for i, s in enumerate(samples):
        check(abs(float(s['elapsed_s']) - i) < .5, 'Разрыв времени sysfs')
        check(MODES[s['stnm']][0] == name and s['ac'] == '1' and s['tuned'] == 'balanced'
              and s['epp'] == pre['initial']['epp'], 'Изменение условий опыта')
    epoch = float(samples[0]['epoch_s']) - float(samples[0]['elapsed_s'])
    meter = parse_meter((run / 'turbostat.log').read_text().splitlines())
    data = intervals(meter, epoch, 180)
    for row in data:
        row['mode'] = name
    for s in samples:
        s['mode'] = name
    common = dict(mode=name, stnm=samples[0]['stnm'], utc_start=start['sample']['utc'],
                  start_c=start['start_c'], trial_bogo_ops=int(ops), trial_duration_s=duration,
                  trial_bogo_ops_per_s=throughput, trial_thermal_counters_changed=bool(end['thermal_delta']))
    summary = []
    for left, right in [(0, 180), (0, 60), (60, 120), (120, 180)]:
        window = [v for v in data if left <= v['from_s'] and v['to_s'] <= right]
        times = [r['to_s'] - r['from_s'] for r in window]
        sec = samples[left:right]

        def mean(key):
            return round(fmean([r[key] for r in window], weights=times), 3)

        def values(key):
            return [float(s[key]) for s in sec]

        summary.append(dict(**common, from_s=left, to_s=right, covered_s=round(sum(times), 3),
                            mean_package_w=mean('package_w'), mean_bzy_mhz=mean('bzy_mhz'),
                            mean_busy_pct=mean('busy_pct'), core_thr=sum(r['core_thr'] for r in window),
                            mean_c=round(fmean(values('package_c')), 2), peak_c=max(values('package_c')),
                            min_pl1_w=min(values('mmio_pl1_w')), max_pl1_w=max(values('mmio_pl1_w')),
                            min_pl2_w=min(values('mmio_pl2_w')), max_pl2_w=max(values('mmio_pl2_w'))))
    return summary, samples, data


def write_csv(path, rows):
    with path.open('x') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def limit_changes(samples):
    previous = None
    for row in samples:
        limits = {k: v for k, v in row.items() if k.startswith(('mmio_', 'msr_'))}
        if limits != previous:
            yield dict(mode=row['mode'], elapsed_s=row['elapsed_s'], package_c=row['package_c'], **limits)
            previous = limits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    trials = [summarize(args.source / name, name) for name in ('Silent', 'Balanced', 'Turbo')]
    args.destination.mkdir(parents=True, exist_ok=False)
    for i, filename in enumerate(('summary.csv', 'samples.csv', 'turbostat.csv')):
        write_csv(args.destination / filename, [row for trial in trials for row in trial[i]])
    write_csv(args.destination / 'limits.csv',
              [row for _, samples, _ in trials for row in limit_changes(samples)])


if __name__ == '__main__':
    main()
