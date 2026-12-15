"""Compare polling and Netlink in one tray process. No writes to power settings."""
import csv
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from indicator_power import BAT, GPU, PROFILE, sample
from tm2121 import LOGS, command, read, require

PLAN = ('poll', 'events', 'events', 'poll', 'events', 'poll', 'poll', 'events')
SECONDS = 60
SKIP = 12
STOCK = 'app-org.tm2121.ProfileIndicator@autostart.service'


def tray():
    import profile_indicator as ui
    from profile_events import EventMonitor, POLL_MS
    from PySide6.QtCore import QSocketNotifier

    class MeasuredIndicator(ui.Indicator):
        reads = 0
        monitor = None

        def __init__(self, initial, demo):
            super().__init__(initial, demo)
            self.control = QSocketNotifier(0, QSocketNotifier.Type.Read)
            self.control.activated.connect(self.request)
            print('ready', flush=True)

        def refresh(self, force=False):
            self.reads += 1
            super().refresh(force)

        def request(self):
            action = sys.stdin.readline().strip()
            if action != 'snapshot':
                if self.monitor is not None:
                    self.monitor.close()
                    self.monitor.deleteLater()
                    self.monitor = None
                if action == 'events':
                    self.monitor = EventMonitor(self)
                elif action == 'poll':
                    self.timer.start(POLL_MS)
                else:
                    self.quit()
                    return
            mode = 'events' if self.monitor and self.monitor.watchdog.isActive() else 'poll'
            print(json.dumps(dict(mode=mode, reads=self.reads, cpu=time.process_time(),
                                  code=self.code, mono=time.monotonic())), flush=True)

    ui.Indicator = MeasuredIndicator
    sys.argv = ['profile_indicator.py', '--poll']
    return ui.main()


def measure(child, out, initial):
    def request(action):
        child.stdin.write(action + '\n')
        child.stdin.flush()
        result = json.loads(child.stdout.readline())
        require(result['mode'] == mode and result['code'] == initial, 'Режим изменился или сработал откат.')
        return result

    require(child.stdout.readline().strip() == 'ready', 'Трей не запустился.')
    proc = Path('/proc') / str(child.pid)
    with (out / 'samples.csv').open('x') as stream, (out / 'intervals.csv').open('x') as stats:
        samples = csv.DictWriter(stream, fieldnames=['block','mode','sec','stnm',*sample(proc)])
        intervals = csv.DictWriter(stats, fieldnames=['block','mode','seconds','reads','cpu_ms'])
        samples.writeheader()
        intervals.writeheader()
        for i, mode in enumerate(PLAN, 1):
            require(read(PROFILE) == initial, 'STNM изменился.')
            request(mode)
            start = time.monotonic()
            print(i, mode, flush=True)
            for sec in range(SECONDS):
                time.sleep(max(0, start + sec - time.monotonic()))
                if sec == SKIP:
                    first = request('snapshot')
                row = sample(proc)
                require(row['ac'] == '0' and row['status'] == 'Discharging' and
                        int(read(BAT / 'capacity')) > 20, 'Проверьте питание.')
                require(abs(row['monotonic_s'] - start - sec) < .75, 'Сбой интервала.')
                samples.writerow(dict(block=i, mode=mode, sec=sec, stnm=initial if sec == 0 else '', **row))
                stream.flush()
            time.sleep(max(0, start + SECONDS - time.monotonic()))
            last = request('snapshot')
            require(read(PROFILE) == initial, 'STNM изменился.')
            intervals.writerow(dict(block=i, mode=mode, seconds=last['mono']-first['mono'],
                                    reads=last['reads']-first['reads'],
                                    cpu_ms=round(1000*(last['cpu']-first['cpu']), 4)))
            stats.flush()


def run():
    require(os.geteuid() != 0, 'Запускать только от пользователя Plasma.')
    require(command('systemctl','--user','is-active',STOCK) == 'active', 'Проверьте службу.')
    require(read(BAT/'status') == 'Discharging' and int(read(BAT/'capacity')) > 20, 'Проверьте батарею.')
    require(read(GPU/'runtime_status') == 'suspended', 'RTX активна.')
    initial = read(PROFILE)
    out = Path(tempfile.mkdtemp(prefix='tm2121-comparison-', dir=LOGS))
    print(out, flush=True)
    try:
        command('systemctl','--user','stop',STOCK)
        with subprocess.Popen([sys.executable, __file__, '--tray'], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                measure(child, out, initial)
            finally:
                child.stdin.close()
                try:
                    child.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    child.terminate()
    finally:
        command('systemctl','--user','start',STOCK)
        print('stock:',command('systemctl','--user','is-active',STOCK), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--tray']:
        sys.exit(tray())
    if sys.argv[1:] != ['--run']:
        sys.exit('После согласования используйте --run для временной замены трея на 8 минут.')
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    run()
