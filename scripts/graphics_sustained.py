#!/usr/bin/env python3
"""One TM2121 4K GPU or mixed CPU/GPU trial. Profiles are selected manually."""
import argparse
import csv
import os
from pathlib import Path
import runpy
import signal
import subprocess
import time
from contextlib import ExitStack

from cpu_sustained import LOAD, METER, FIELDS, cpu, sample, verify
from profile_indicator import MODES
from tm2121 import command, log, now, require, save_json, sha256

gpu = runpy.run_path(str(Path(__file__).with_name('fedora-rtx2050.py')))
GL_HASH = 'e37e6d7c2ce799a3204ade62681a9f46f13195810353d310a1fc7e7333975844'


def stop(proc):
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def start_meter(out):
    path = out / 'turbostat.log'
    with path.open('x') as raw:
        meter = subprocess.Popen(METER, stdout=raw, stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 90
    while not any(line.split() == FIELDS for line in path.read_text().splitlines()):
        require(meter.poll() is None and time.monotonic() < deadline, 'Нет показаний turbostat')
        time.sleep(.1)
    return meter


def trial(root, gl, mode, mixed):
    require(os.geteuid() != 0 and len(os.sched_getaffinity(0)) == 16, 'Нужны обычный пользователь и 16 CPU.')
    name = MODES[mode][0]
    kind = 'mixed' if mixed else 'gpu'
    binary = gl / 'usr/bin/glmark2'
    require(sha256(binary) == GL_HASH, 'Изменилась сборка glmark2.')
    sensor = cpu['temperature_file']()
    baseline = sample(sensor)
    verify(baseline, mode, baseline)
    ident = gpu['query']('name', 'pci.bus_id', 'driver_version', 'vbios_version')
    require(ident['name'] == 'NVIDIA GeForce RTX 2050', 'Нужна RTX 2050.')
    gpu['query'](*gpu['FIELDS'])
    out = root / kind / name
    out.mkdir(parents=True)
    workload = [str(binary), '--off-screen', '--frame-end', 'finish', '--size', '3840x2160',
                '--data-path', str(gl / 'usr/share/glmark2'), '--benchmark', 'terrain:duration=180',
                '--results-file', str(out / 'fps.csv')]
    log(out, f'{kind} {name} · ожидание охлаждения')
    until = time.monotonic() + 240
    cool = 0
    with (out / 'cooldown.csv').open('x') as f:
        print('utc,cpu_c,gpu_c', file=f)
        while cool < 3:
            before = sample(sensor)
            verify(before, mode, baseline)
            temp = gpu['temperature']()
            print(now(), before['package_c'], temp, sep=',', file=f, flush=True)
            require(time.monotonic() < until, 'Охлаждение заняло более 4 мин.')
            cool = cool + 1 if temp <= 49 and before['package_c'] <= 55 else 0
            time.sleep(1)
    meter = start_meter(out) if mixed else None
    initial = sample(sensor)
    verify(initial, mode, baseline)
    temp = gpu['temperature']()
    counters = cpu['thermal_counters']()
    save_json(out, 'setup.json', dict(kind=kind, mode=name, initial=initial, gpu=ident,
              gpu_c=temp, kernel=os.uname().release, gl_sha256=GL_HASH, prime=gpu['PRIME'],
              workload=workload, load=LOAD if mixed else None, meter=METER if mixed else None,
              packages=command('rpm', '-q', 'stress-ng', 'kernel-tools', 'tuned'), thermal=counters))
    log(out, f'{kind} {name} · старт GPU {temp} °C, CPU {initial["package_c"]} °C')
    with ExitStack() as stack:
        def launch(cmd, filename, env):
            stream = stack.enter_context((out / filename).open('x'))
            proc = subprocess.Popen(cmd, stdout=stream, stderr=subprocess.STDOUT,
                                    env={**os.environ, 'LC_ALL':'C', **env}, start_new_session=True)
            stack.callback(stop, proc)
            return proc

        raw = stack.enter_context((out / 'samples.csv').open('x', newline=''))
        start = time.monotonic()
        render = launch(workload, 'glmark2.log', gpu['PRIME'])
        offset = time.monotonic() - start
        stress = launch(LOAD, 'stress-ng.log', {}) if mixed else None
        save_json(out, 'start.json', dict(utc=now(), start_epoch_s=time.time()-(time.monotonic()-start),
                                         stress_offset_s=offset if mixed else None))
        tick = 0
        while render.poll() is None or (stress and stress.poll() is None):
            elapsed = time.monotonic() - start
            require(elapsed < 200, 'Превышено время нагрузки.')
            for proc in (render, stress):
                if proc and proc.poll() is not None:
                    require(proc.returncode == 0 and elapsed >= 179, 'Нагрузка завершилась досрочно.')
            require(not meter or meter.poll() is None, 'Сбор мощности завершён досрочно.')
            row = dict(kind=kind, mode=name, elapsed_s=round(elapsed, 4), **sample(sensor),
                       **gpu['query'](*gpu['FIELDS']))
            if not tick:
                writer = csv.DictWriter(raw, fieldnames=row.keys())
                writer.writeheader()
            writer.writerow(row)
            raw.flush()
            verify(row, mode, baseline)
            require(float(row['temperature.gpu']) < 85, 'Остановка при температуре GPU от 85 °C.')
            if tick % 30 == 0:
                log(out, f'{name} {elapsed:.1f} с · GPU {row["power.draw"]} Вт, {row["temperature.gpu"]} °C, CPU {row["package_c"]} °C')
            tick += 1
            time.sleep(max(0, start + tick - time.monotonic()))
        require(render.returncode == 0 and (not stress or stress.returncode == 0), 'Ошибка нагрузки.')
    after = cpu['thermal_counters']()
    end = sample(sensor)
    verify(end, mode, baseline)
    if meter:
        require(meter.wait(timeout=18) == 0, 'Ошибка turbostat.')
    with (out / 'fps.csv').open() as f:
        identity, result = csv.reader(f)
    require(ident['name'] in identity[4] and result[3] == 'Success', 'Неверный рендерер или результат.')
    save_json(out, 'end.json', dict(sample=end, fps=int(result[1]), renderer=identity[4],
              thermal_delta={k:v-counters[k] for k,v in after.items() if v != counters[k]}))
    log(out, f'{kind} {name} завершён · {result[1]} FPS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('gl', type=Path)
    parser.add_argument('mode', choices=MODES)
    parser.add_argument('--mixed', action='store_true')
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    trial(args.out.resolve(strict=True), args.gl.resolve(strict=True), args.mode, args.mixed)
