#!/usr/bin/env python3
"""Read TM2121 STNM and display its hardware mode in Plasma."""
import argparse
from pathlib import Path
import signal
import sys

STNM = Path('/sys/kernel/tm2121_funr/stnm')
MODES = {
    '0x01': ('Balanced', 'speedometer'),
    '0x02': ('Silent', 'battery-profile-powersave'),
    '0x03': ('Turbo', 'battery-profile-performance'),
}


def read_mode():
    try:
        code = STNM.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        raise RuntimeError(f'Нет {STNM}. Индикатор не загружает модуль tm2121-funr.') from None
    except (OSError, UnicodeError) as error:
        raise RuntimeError(f'Не удалось прочитать STNM. {error}') from error
    if code not in MODES:
        raise RuntimeError(f'Неизвестный STNM {code!r}.')
    return code


def show_osd(icon, text):
    from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

    message = QDBusMessage.createMethodCall(
        'org.kde.plasmashell', '/org/kde/osdService', 'org.kde.osdService', 'showText')
    message.setAutoStartService(False)
    message.setArguments([icon, text])
    reply = QDBusConnection.sessionBus().call(message, QDBus.CallMode.Block, 800)
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        print(f'OSD Plasma недоступен. {reply.errorMessage()}', file=sys.stderr)


class Indicator:
    def __init__(self, initial, demo):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon

        self.demo = demo
        self.tray = QSystemTrayIcon()
        self.menu = QMenu()
        self.current = self.menu.addAction('')
        self.current.setEnabled(False)
        self.menu.addAction('Показать режим', self.show_current)
        if demo:
            self.menu.addAction('Следующий пример', self.next_example)
        self.menu.addSeparator()
        self.menu.addAction('Выход', self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activated)
        self.update(initial)
        self.tray.show()
        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh)
        if not demo:
            # The diagnostic sysfs attribute has no change notifications.
            self.timer.start(500)

    def update(self, code):
        from PySide6.QtGui import QIcon

        self.code = code
        name, self.icon = MODES.get(code, ('Режим недоступен', 'dialog-warning'))
        self.label = ('Демо · ' if self.demo else '') + name
        self.current.setText(self.label)
        self.tray.setToolTip(f'Xiaomi Book Pro 16 · {self.label}')
        group = 'actions' if self.icon == 'speedometer' else 'status'
        fallback = QIcon(f'/usr/share/icons/breeze/{group}/22/{self.icon}.svg')
        self.tray.setIcon(QIcon.fromTheme(self.icon, fallback))

    def refresh(self, force=False):
        try:
            code = read_mode()
        except RuntimeError as error:
            if self.code is not None:
                self.update(None)
                print(error, file=sys.stderr)
            return
        previous = self.code
        if code != previous:
            self.update(code)
        if force or (previous is not None and code != previous):
            show_osd(self.icon, self.label)

    def show_current(self):
        if self.demo:
            show_osd(self.icon, self.label)
        else:
            self.refresh(force=True)

    def next_example(self):
        self.update({'0x01': '0x03', '0x03': '0x02', '0x02': '0x01'}[self.code])
        self.show_current()

    def activated(self, reason):
        if reason == self.tray.ActivationReason.Trigger:
            self.show_current()

    def quit(self):
        from PySide6.QtWidgets import QApplication

        self.timer.stop()
        self.tray.hide()
        QApplication.quit()


def main():
    parser = argparse.ArgumentParser(description='Аппаратный профиль Xiaomi TM2121 в трее Plasma.')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--status', action='store_true', help='Прочитать режим и выйти')
    group.add_argument('--demo', action='store_true', help='Примеры в трее без чтения оборудования')
    args = parser.parse_args()
    try:
        initial = '0x01' if args.demo else read_mode()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    if args.status:
        print(f'{MODES[initial][0]} (STNM {initial})')
        return 0

    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    app = QApplication([sys.argv[0]])
    app.setApplicationName('Xiaomi TM2121')
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print('Системный лоток недоступен. Запустите индикатор в сеансе Plasma.', file=sys.stderr)
        return 1
    indicator = Indicator(initial, args.demo)
    signal.signal(signal.SIGINT, lambda *_: indicator.quit())
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
