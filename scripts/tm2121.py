import argparse
import errno
import fcntl
import hashlib
import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / 'logs'
SYS = Path('/sys')
BUS = SYS / 'bus/wmi'
CONTROL = 'B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B-4'
EVENT = '46C93E13-EE9B-4262-8488-563BCA757FEF-0'
STOCK = 'bitland-mifs-wmi'
DIAG = 'bitland-mifs-wmi-tm2121-diag'
DIAG_MODULE = DIAG.replace('-', '_')
KO = ROOT / 'driver/build' / (DIAG + '.ko')
RELEASE = '7.3.8-300.fc45.x86_64'
SERVICES = ('tuned-ppd.service', 'tuned.service')  # Stop the dependent unit first.
MIFS = re.compile(
    r'TM2121 MIFS GET fn=(0x08|0x13) pid=(\d+) ret=(-?\d+) '
    r'in=([0-9a-f]{64})(?: out_len=(\d+))? out=([0-9a-f]{64}|unavailable)\b'
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args):
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'{" ".join(map(str, args))}: {result.stderr.strip() or result.returncode}')
    return result.stdout.strip()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def read(path):
    return path.read_text().strip()


def sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def boot_id():
    return read(Path('/proc/sys/kernel/random/boot_id'))


def save(run, name, content):
    with tempfile.NamedTemporaryFile(mode='w', dir=run, delete=False) as file:
        tmp = Path(file.name)
        try:
            file.write(content)
            file.flush()
            os.fchmod(file.fileno(), 0o644)
            tmp.replace(run / name)
        finally:
            tmp.unlink(missing_ok=True)


def save_json(run, name, data):
    save(run, name, json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def append(run, name, message):
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
    with os.fdopen(os.open(run / name, flags, 0o644), 'a') as file:
        file.write(message + '\n')


def log(run, message):
    append(run, 'actions.log', f'{now()} {message}')
    print(message, flush=True)


def binding(device):
    path = BUS / 'devices' / device
    driver = path / 'driver'
    return {'driver': Path(os.readlink(driver)).name if driver.is_symlink() else None,
            'override': read(path / 'driver_override')}


def sys_write(run, path, value):
    log(run, f'Запись {value!r} в {path}')
    data = (value + '\n').encode('ascii')
    fd = os.open(path, os.O_WRONLY | os.O_CLOEXEC)
    try:
        # A buffered stream can attempt another flush if sysfs rejects the write.
        if os.write(fd, data) != len(data):
            raise OSError(errno.EIO, 'Неполная запись в sysfs', path)
    finally:
        os.close(fd)


def service_states():
    states = {}
    for unit in SERVICES:
        try:
            fields = command('systemctl', 'show', '-p', 'LoadState,ActiveState,SubState', unit)
            states[unit] = dict(line.split('=', 1) for line in fields.splitlines())
        except RuntimeError as err:
            states[unit] = {'error': str(err)}
    return states


def power_sources():
    root = SYS / 'class/power_supply'
    paths = [root / 'ADP1', *sorted(root.glob('ucsi-source-*'))]
    return {path.name: read(path / 'online') for path in paths if (path / 'online').is_file()}


def snapshot():
    dmi = SYS / 'class/dmi/id'
    stock_file = Path(command('modinfo', '-n', STOCK))
    return {
        'time': now(), 'boot': boot_id(), 'release': os.uname().release,
        'dmi': [read(dmi / field) for field in ('sys_vendor', 'product_name', 'board_name')],
        'bios': read(dmi / 'bios_version'), 'control': binding(CONTROL), 'event': binding(EVENT),
        'vermagic': command('modinfo', '-F', 'vermagic', KO),
        'stock_vermagic': command('modinfo', '-F', 'vermagic', STOCK),
        'stock_file': str(stock_file), 'stock_sha256': sha256(stock_file),
        'diag_sha256': sha256(KO), 'diag_loaded': (SYS / 'module' / DIAG_MODULE).is_dir(),
        'services': service_states(), 'power': power_sources(),
    }


def check_baseline(info):
    require(info['release'] == RELEASE and info['vermagic'].split()[:1] == [RELEASE]
            and info['vermagic'] == info['stock_vermagic'], 'Ядро и vermagic не совпадают.')
    require(info['dmi'] == ['TIMI', 'Xiaomi Book Pro 16 2022', 'TM2121'], 'DMI отличается от TM2121.')
    require(info['control'] == {'driver': STOCK, 'override': '(null)'}, 'Управляющая привязка отличается от исходной.')
    require(info['event'] == {'driver': 'redmi-wmi', 'override': '(null)'}, 'Событийная привязка отличается от исходной.')
    require(not info['diag_loaded'], 'Диагностический модуль уже загружен.')


def preflight():
    LOGS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    run = Path(tempfile.mkdtemp(prefix=f'tm2121-{stamp}-', dir=LOGS))
    info = snapshot()
    save_json(run, 'preflight.json', info)
    check_baseline(info)
    print(run)


def journal_cursor():
    line = command('journalctl', '-k', '-b', '-n', '1', '-o', 'json', '--no-pager')
    require(bool(line), 'Журнал ядра недоступен. Перепривязка не начата.')
    return json.loads(line)['__CURSOR']


def collect_journal(run, state):
    journal_boot_id = state['baseline']['boot'].replace('-', '')
    kernel = command('journalctl', '-k', '--boot=' + journal_boot_id,
                     '--after-cursor=' + state['cursor'], '-o', 'short-iso-precise', '--no-pager')
    save(run, 'kernel.log', kernel + '\n')
    lines = [line for line in kernel.splitlines() if 'TM2121 MIFS GET' in line]
    save(run, 'mifs.log', ''.join(line + '\n' for line in lines))
    return lines


def load_state(run):
    state = json.loads(read(run / 'state.json'))
    require(state['baseline']['boot'] == boot_id(), 'Сессия относилась к другой загрузке ядра.')
    return state


def run_systemctl(run, action, units):
    if units:
        log(run, f'systemctl {action} {" ".join(units)}')
        command('systemctl', action, *units)


def rollback(run, state):
    if state['phase'] == 'restored':
        log(run, 'Откат уже завершён.')
        return

    baseline = state['baseline']
    failures = []
    try:
        current = binding(CONTROL)
        require(current['driver'] in (None, STOCK, DIAG)
                and current['override'] in ('(null)', STOCK, DIAG),
                'Управляющая привязка изменена другим процессом.')
        if current['driver'] != STOCK:
            sys_write(run, BUS / 'devices' / CONTROL / 'driver_override', STOCK)
            if current['driver'] == DIAG:
                sys_write(run, BUS / 'drivers' / DIAG / 'unbind', CONTROL)
            if binding(CONTROL)['driver'] is None:
                sys_write(run, BUS / 'drivers' / STOCK / 'bind', CONTROL)
        require(binding(CONTROL)['driver'] == STOCK, 'Штатный драйвер не привязан.')
        if binding(CONTROL)['override'] != baseline['control']['override']:
            sys_write(run, BUS / 'devices' / CONTROL / 'driver_override', '')
        if (SYS / 'module' / DIAG_MODULE).is_dir():
            log(run, f'rmmod {DIAG_MODULE}')
            command('rmmod', DIAG_MODULE)
        require(binding(CONTROL) == baseline['control'], 'Не совпадает управляющая привязка после отката.')
        require(sha256(Path(baseline['stock_file'])) == baseline['stock_sha256'], 'Изменился хеш штатного модуля.')
    except (RuntimeError, OSError) as err:
        failures.append(str(err))

    try:
        states = service_states()
        if state['pause_tuned']:
            units = [u for u in SERVICES if baseline['services'][u]['ActiveState'] == 'inactive'
                     and states[u].get('ActiveState') == 'active']
            run_systemctl(run, 'stop', units)
        units = [u for u in reversed(state['stopping']) if states[u].get('ActiveState') != 'active']
        run_systemctl(run, 'start', units)
        require(binding(EVENT) == baseline['event'], 'Событийная привязка отличается от исходной.')
        states = service_states()
        if state['pause_tuned']:
            require(all(states[u].get('ActiveState') == baseline['services'][u]['ActiveState']
                        for u in SERVICES), 'Исходное состояние служб не восстановлено.')
        save_json(run, 'restored.json', {'time': now(), 'control': binding(CONTROL),
                                         'event': binding(EVENT), 'services': states})
    except (RuntimeError, OSError) as err:
        failures.append(str(err))

    try:
        command('journalctl', '--sync')
    except RuntimeError as err:
        log(run, f'Синхронизация журнала недоступна: {err}')
    try:
        collect_journal(run, state)
        write_report(run)
    except (RuntimeError, OSError) as err:
        failures.append(str(err))

    state['phase'] = 'rollback-incomplete' if failures else 'restored'
    save_json(run, 'state.json', state)
    require(not failures, 'Откат или запись журналов требует проверки: ' + ' | '.join(failures))
    log(run, 'Штатная WMI-привязка восстановлена. Журналы сохранены.')


def bind(run, pause_tuned):
    require(not (run / 'state.json').exists(), 'Эта сессия уже использована. Запустите preflight заново.')
    expected = json.loads(read(run / 'preflight.json'))
    baseline = snapshot()
    check_baseline(baseline)
    require(all(baseline[key] == expected[key] for key in ('boot', 'diag_sha256', 'stock_sha256')),
            'Ядро или модуль изменились после preflight.')
    stopping = []
    if pause_tuned:
        for unit, info in baseline['services'].items():
            require(info.get('LoadState') == 'loaded' and info.get('ActiveState') in ('active', 'inactive'),
                    f'Состояние {unit} нельзя зафиксировать перед остановкой.')
        require(not (baseline['services'][SERVICES[0]]['ActiveState'] == 'active' and
                     baseline['services'][SERVICES[1]]['ActiveState'] != 'active'),
                'Состояние зависимых служб TuneD непоследовательно.')
        stopping = [u for u in SERVICES if baseline['services'][u]['ActiveState'] == 'active']
    state = {'baseline': baseline, 'cursor': journal_cursor(), 'pause_tuned': pause_tuned,
             'stopping': stopping, 'phase': 'binding'}
    save_json(run, 'state.json', state)
    try:
        run_systemctl(run, 'stop', stopping)
        if pause_tuned:
            states = service_states()
            require(all(states[u].get('ActiveState') in ('inactive', 'failed') for u in SERVICES),
                    'TuneD не остановлен.')
        log(run, f'insmod {KO}')
        command('insmod', KO)
        sys_write(run, BUS / 'devices' / CONTROL / 'driver_override', DIAG)
        sys_write(run, BUS / 'drivers' / STOCK / 'unbind', CONTROL)
        sys_write(run, BUS / 'drivers' / DIAG / 'bind', CONTROL)
        require(binding(CONTROL) == {'driver': DIAG, 'override': DIAG}, 'Диагностическая привязка не подтверждена.')
        require(binding(EVENT) == baseline['event'], 'Событийная привязка изменилась.')
        state['phase'] = 'bound'
        save_json(run, 'state.json', state)
        collect_journal(run, state)
        log(run, 'Диагностический драйвер привязан к управляющему GUID.')
    except (RuntimeError, OSError, KeyboardInterrupt) as err:
        log(run, f'Ошибка привязки: {err}. Начат автоматический откат.')
        rollback(run, state)
        raise


def profile_file():
    parent = (BUS / 'devices' / CONTROL).resolve(strict=True)
    files = [p / 'profile' for p in (SYS / 'class/platform-profile').glob('*')
             if (p / 'device').resolve() == parent and (p / 'profile').is_file()]
    require(len(files) == 1, 'Интерфейс профиля управляющего GUID не найден однозначно.')
    return files[0]


def rapl_counter():
    zones = [p for p in (SYS / 'class/powercap').glob('intel-rapl:*') if p.name.count(':') == 1
             and read(p / 'name').startswith('package-')]
    require(len(zones) == 1, 'Для измерения нужен однозначный счётчик Intel RAPL package.')
    return zones[0]


def rapl_interval(zone, duration):
    energy = zone / 'energy_uj'
    maximum = int(read(zone / 'max_energy_range_uj'))
    began = time.monotonic()
    first = int(read(energy))
    time.sleep(duration)
    last = int(read(energy))
    seconds = time.monotonic() - began
    return {'watts': round(((last - first) % maximum) / 1e6 / seconds, 3), 'seconds': seconds,
            'energy_start_uj': first, 'energy_end_uj': last, 'zone': read(zone / 'name')}


def cpu_power(run, label):
    zone = rapl_counter()
    int(read(zone / 'energy_uj'))  # Verify access before starting the workload.
    load = ['stress-ng', '--cpu', '0', '--cpu-method', 'int64', '--timeout', '20s', '--metrics-brief']
    with tempfile.TemporaryFile(mode='w+t') as output:
        with subprocess.Popen(load, stdout=output, stderr=subprocess.STDOUT, text=True) as proc:
            try:
                time.sleep(5)
                require(proc.poll() is None, 'Нагрузка закончилась до измерения RAPL.')
                power = rapl_interval(zone, 10)
                require(proc.poll() is None, 'Нагрузка закончилась в окне измерения RAPL.')
                require(proc.wait(timeout=20) == 0, 'stress-ng сообщил об ошибке.')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()
                output.seek(0)
                append(run, 'cpu-load.log', f'{now()} {label}\n{output.read().rstrip()}')
    return dict(power, workload='stress-ng int64')


def capture(run, args):
    state = load_state(run)
    require(state['phase'] == 'bound' and binding(CONTROL) == {'driver': DIAG, 'override': DIAG},
            'Диагностический драйвер не привязан в этой сессии.')
    require(binding(EVENT) == state['baseline']['event'], 'Событийная привязка изменилась.')
    if state['pause_tuned']:
        require(all(info.get('ActiveState') in ('inactive', 'failed') for info in service_states().values()),
                'TuneD или tuned-ppd снова запущен либо его состояние недоступно.')
    power = power_sources()
    require(power.get('ADP1') == args.online, f'Ожидается ADP1/online={args.online}, получено {power.get("ADP1")}.')
    path = profile_file()
    function = '0x13' if args.allow_profile_set else '0x08'
    sample = {'time': now(), 'label': args.label, 'power': power, 'pid': os.getpid(), 'fn': function}
    try:
        previous = set(collect_journal(run, state))
    except (OSError, RuntimeError) as err:
        raise RuntimeError(f'Недоступен журнал до пробы: {err}') from err
    try:
        if args.allow_profile_set:
            sys_write(run, path, 'balanced-performance')
            sample['sysfs'] = 'SET returned success'
        else:
            sample['sysfs'] = read(path)
    except OSError as err:
        sample['sysfs'] = f'errno={err.errno} {err.strerror}'

    try:
        for _ in range(10):
            lines = collect_journal(run, state)
            matches = [line for line in lines if (match := MIFS.search(line))
                       and match[1] == function and int(match[2]) == sample['pid'] and line not in previous]
            if matches:
                sample['mifs_lines'] = matches
                break
            time.sleep(0.2)
        require(len(sample.get('mifs_lines', [])) == 1, 'В журнале нет однозначного ответа для PID пробы.')
        if args.measure_cpu:
            sample['cpu'] = cpu_power(run, args.label)
        elif getattr(args, 'measure_idle', False):
            try:
                sample['cpu'] = dict(rapl_interval(rapl_counter(), 2), workload='passive')
            except (OSError, RuntimeError) as err:
                sample['rapl_error'] = str(err)
        sample['power_after'] = power_sources()
        require(sample['power_after'] == sample['power'], 'Состояние источников питания изменилось во время пробы.')
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as err:
        sample['error'] = str(err)
        raise
    finally:
        append(run, 'samples.jsonl', json.dumps(sample, ensure_ascii=False))
        write_report(run)
        log(run, f'{args.label}: GET {function}, sysfs={sample["sysfs"]}')


def write_report(run):
    samples_file = run / 'samples.jsonl'
    samples = [json.loads(line) for line in samples_file.read_text().splitlines()] if samples_file.exists() else []
    by_line = {line: sample for sample in samples for line in sample.get('mifs_lines', [])}
    rows = ['# Ответы MIFS TM2121', '',
            'Смещения считаются с нуля. Жирным отмечены байты, отличающиеся от первого 32-байтного ответа той же функции.', '',
            '| Проба | GET | ret | ADP1 | CPU Package, Вт | Изменённые смещения | Ответ |',
            '| --- | --- | --- | --- | --- | --- | --- |']
    reference = {}
    mifs_log = run / 'mifs.log'
    lines = mifs_log.read_text().splitlines() if mifs_log.exists() else []
    for line in lines:
        match = MIFS.search(line)
        if not match:
            continue
        fn, _, ret, _, _, raw = match.groups()
        sample = by_line.get(line, {})
        label = sample.get('label', 'фон') + ' ' + line.split(maxsplit=1)[0]
        changed = []
        if raw != 'unavailable':
            values = bytes.fromhex(raw)
            first = reference.setdefault(fn, values)
            changed = [i for i, (a, b) in enumerate(zip(first, values)) if a != b]
            raw = ' '.join(f'**{value:02x}**' if i in changed else f'{value:02x}'
                           for i, value in enumerate(values))
        offsets = ', '.join(f'`0x{i:02x}`' for i in changed) or '—'
        watts = sample.get('cpu', {}).get('watts', '—') if 'error' not in sample else '—'
        rows.append(f'| {label} | {fn} | {ret} | {sample.get("power", {}).get("ADP1", "—")} | {watts} | {offsets} | {raw} |')
    for sample in samples:
        if sample.get('error'):
            rows.extend(['', f'Проба `{sample["label"]}` ({sample["time"]}): {sample["error"]}'])
    rows.extend(['', 'Для анализа сравнить байты `0–1`, `2`, `4` и `30–31` с MOF, '
                 'ответами TM2107/TM2135 и последовательностью событий AML. '
                 'Транспортный `ret` указан отдельно от статуса внутри буфера.'])
    save(run, 'responses.md', '\n'.join(rows) + '\n')


def session(run, args):
    """Keep one authenticated process for the GET-only experiment and its rollback."""
    key_event = struct.Struct('@llHHi')
    # EV_KEY, KEY_PERFORMANCE, key-down. The event is only a sampling trigger.
    performance_pressed = (1, 0x2bd, 1)
    devices = list((BUS / 'devices' / EVENT / 'input').glob('input*/event*'))
    require(len(devices) == 1, 'Устройство ввода событийного WMI GUID не определено.')
    flags = os.O_RDONLY | os.O_NONBLOCK
    fd = os.open(Path('/dev/input') / devices[0].name, flags)

    def wait_for(online=None):
        until = time.monotonic() + 180
        while time.monotonic() < until:
            if online is not None and power_sources().get('ADP1') == online:
                return
            ready, _, _ = select.select([fd, sys.stdin], [], [], 0.25)
            if sys.stdin in ready:
                reply = sys.stdin.readline().strip()
                if reply in ('', 'stop'):
                    raise KeyboardInterrupt
                if reply == 'sample' and online is None:
                    return
            if fd in ready:
                events = os.read(fd, key_event.size * 32)
                if online is None and any(event[2:] == performance_pressed
                                          for event in key_event.iter_unpack(events)):
                    log(run, 'Получен KEY_PERFORMANCE. Выполняется проба GET.')
                    return
        raise RuntimeError('Истекло время ожидания. Выполняется откат.')

    try:
        require(power_sources().get('ADP1') == '1', 'Перед началом подключите штатную зарядку.')
        bind(run, args.pause_tuned)
        try:
            for label, online, instruction in (
                ('ac', '1', ''),
                ('battery', '0', 'Отключите штатную зарядку и дождитесь сообщения о пробе.'),
                ('reconnected', '1', 'Подключите ту же зарядку и дождитесь сообщения о пробе.'),
            ):
                if instruction:
                    log(run, instruction)
                    wait_for(online)
                probe = argparse.Namespace(label=f'{label}-baseline', online=online,
                                           allow_profile_set=False, measure_cpu=False, measure_idle=True)
                capture(run, probe)
                for index in range(1, 4):
                    log(run, f'{label}: ожидаю Fn+K {index}/3.')
                    wait_for()
                    probe.label = f'{label}-fnk-{index}'
                    capture(run, probe)
        finally:
            rollback(run, load_state(run))
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description='Аппаратное исследование MIFS TM2121')
    actions = parser.add_subparsers(dest='action', required=True)
    actions.add_parser('preflight')
    for name in ('bind', 'capture', 'rollback', 'session'):
        action = actions.add_parser(name)
        action.add_argument('run', type=Path)
        if name in ('bind', 'session'):
            action.add_argument('--pause-tuned', action='store_true')
        if name == 'capture':
            action.add_argument('label')
            action.add_argument('--online', required=True, choices=('0', '1'))
            action.add_argument('--measure-cpu', action='store_true')
            action.add_argument('--allow-profile-set', action='store_true')
    args = parser.parse_args()
    if args.action == 'preflight':
        preflight()
        return
    require(os.geteuid() == 0, 'Для этого шага нужен root после согласования.')
    run = args.run.resolve(strict=True)
    require(run.parent == LOGS and run.is_dir() and run.name.startswith('tm2121-'),
            'Укажите каталог сессии, созданный preflight в logs/.')
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    with os.fdopen(os.open(LOGS / '.tm2121.lock', flags, 0o644), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'bind':
            bind(run, args.pause_tuned)
        elif args.action == 'session':
            session(run, args)
        elif args.action == 'capture':
            require(re.fullmatch(r'[A-Za-z0-9_-]+', args.label), 'Недопустимая метка пробы.')
            require(not args.allow_profile_set or args.online == '1', 'GET 0x13 через SET согласуется только для штатного адаптера.')
            capture(run, args)
        else:
            rollback(run, load_state(run))


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, KeyboardInterrupt) as error:
        print(f'Ошибка: {error or "прервано"}', file=sys.stderr)
        sys.exit(1)
