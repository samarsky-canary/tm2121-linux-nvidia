#!/usr/bin/env python3
"""Check and export sustained GPU and mixed trials. No hardware access."""
import argparse
import csv
import json
from pathlib import Path
import re
from statistics import median, fmean

from cpu_summary import check, parse_meter, intervals, write_csv
from profile_indicator import MODES


def validate(samples, kind, mode):
    check(len(samples) == 180, f'{kind} {mode} · неполная серия')
    for i, row in enumerate(samples):
        check(abs(float(row['elapsed_s']) - i) < .5, f'Разрыв измерений около секунды {i}')
        check(row['kind'] == kind and MODES[row['stnm']][0] == row['mode'] == mode,
              'Несовпадение STNM или нагрузки')
        check(row['ac'] == '1' and row['tuned'] == 'balanced' and row['epp'] == 'balance_performance',
              'Изменение питания или политики ОС')


def cpu_fields(meter, left, right):
    rows = [r for r in meter if r['from_s'] >= left and r['to_s'] <= right]
    durations = [r['to_s'] - r['from_s'] for r in rows]

    def mean(k):
        return round(fmean([r[k] for r in rows], weights=durations), 3) if rows else None

    return dict(cpu_covered_s=round(sum(durations), 3) if rows else None,
                cpu_mean_w=mean('package_w'), mean_bzy_mhz=mean('bzy_mhz'),
                mean_busy_pct=mean('busy_pct'), core_thr=sum(r['core_thr'] for r in rows) if rows else None)


def gpu_fields(rows):
    def values(k):
        return [float(r[k]) for r in rows]

    def active(k):
        states = [r['clocks_event_reasons.' + k] for r in rows]
        return states.count('Active') if set(states) <= {'Active', 'Not Active'} else None

    return dict(samples=len(rows), gpu_median_w=median(values('power.draw')),
                gpu_mean_w=round(fmean(values('power.draw')), 3),
                gpu_min_w=min(values('power.draw')), gpu_max_w=max(values('power.draw')),
                gpu_median_pct=median(values('utilization.gpu')),
                graphics_median_mhz=median(values('clocks.current.graphics')),
                memory_median_mhz=median(values('clocks.current.memory')),
                gpu_median_c=median(values('temperature.gpu')), gpu_peak_c=max(values('temperature.gpu')),
                cpu_peak_c=max(values('package_c')), gpu_limit_min_w=min(values('enforced.power.limit')),
                gpu_limit_max_w=max(values('enforced.power.limit')),
                pl1_min_w=min(values('mmio_pl1_w')), pl1_max_w=max(values('mmio_pl1_w')),
                pl2_min_w=min(values('mmio_pl2_w')), pl2_max_w=max(values('mmio_pl2_w')),
                **{reason + '_n': active(reason) for reason in
                   ('gpu_idle', 'sw_power_cap', 'reliability', 'hw_thermal_slowdown', 'sw_thermal_slowdown',
                    'hw_slowdown', 'hw_power_brake_slowdown', 'board_limit')})


def summarize(run):
    kind, mode = run.parent.name, run.name
    setup, start, end = [json.loads((run / f'{key}.json').read_text()) for key in ('setup', 'start', 'end')]
    with (run / 'fps.csv').open() as f:
        ident, result = csv.reader(f)
    check('RTX 2050' in ident[4] and '3840x2160' in ident[7] and result[0] == '[terrain] duration=180'
          and result[3] == 'Success' and int(result[1]) == end['fps'], 'Неверная сцена, GPU или FPS')
    with (run / 'samples.csv').open() as f:
        samples = [s for s in csv.DictReader(f) if float(s['elapsed_s']) < 180]
    validate(samples, kind, mode)
    meter = []
    throughput = None
    if kind == 'mixed':
        stress = (run / 'stress-ng.log').read_text()
        match = re.search(r'metrc:.*?\]\s+cpu\s+\d+\s+([\d.]+)\s+[\d.]+\s+[\d.]+\s+([\d.]+)', stress)
        check(match and 'successful run completed' in stress and 'passed: 16: cpu (16)' in stress
              and 179.9 <= float(match[1]) <= 181, 'Не подтверждены 180 секунд нагрузки CPU')
        throughput = float(match[2])
        ticks = parse_meter((run / 'turbostat.log').read_text().splitlines())
        meter = intervals(ticks, start['start_epoch_s'], 180)
        for row in meter:
            row.update(kind=kind, mode=mode)
    common = dict(kind=kind, mode=mode, stnm=samples[0]['stnm'], utc_start=start['utc'],
                  cpu_start_c=setup['initial']['package_c'], gpu_start_c=setup['gpu_c'],
                  trial_fps=end['fps'], trial_bogo_ops_per_s=throughput,
                  trial_thermal_counters_changed=bool(end['thermal_delta']))
    summary = []
    for left, right in [(7,177), (7,57), (67,117), (127,177)]:
        summary.append(dict(**common, from_s=left, to_s=right, **gpu_fields(samples[left:right]),
                            **cpu_fields(meter, left, right)))
    return summary, samples, meter


def export(source, destination, include_mixed=False):
    kinds = ('gpu', 'mixed') if include_mixed else ('gpu',)
    trials = [summarize(source / kind / mode) for kind in kinds
              for mode in ('Silent', 'Balanced', 'Turbo')]
    destination.mkdir(parents=True, exist_ok=False)
    for n, file in enumerate(('summary.csv', 'samples.csv', 'turbostat.csv')):
        rows = [row for trial in trials for row in trial[n]]
        if rows:
            if not include_mixed and n == 0:
                rows = [{k: v for k, v in row.items() if k not in
                         ('trial_bogo_ops_per_s', 'cpu_covered_s', 'cpu_mean_w', 'mean_bzy_mhz',
                          'mean_busy_pct', 'core_thr')} for row in rows]
            write_csv(destination / file, rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--include-mixed', action='store_true')
    args = parser.parse_args()
    export(args.source, args.destination, args.include_mixed)
