"""Build the read-only TM2121 helper for the running Fedora kernel."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

DRIVER = Path(__file__).resolve().parents[1] / 'driver'
DMI = {
    'sys_vendor': 'TIMI',
    'product_name': 'Xiaomi Book Pro 16 2022',
    'board_name': 'TM2121',
    'bios_version': 'XMAAD6B0P1717',
}


def vermagic(module):
    return subprocess.check_output(
        ['/usr/bin/modinfo', '-F', 'vermagic', module], text=True).strip()


def prepare(load=False):
    if os.geteuid() == 0:
        raise RuntimeError('Запускайте индикатор от обычного пользователя.')
    for field, expected in DMI.items():
        if (Path('/sys/class/dmi/id') / field).read_text().strip() != expected:
            raise RuntimeError(f'Несовместимое оборудование или BIOS ({field}).')
    release = os.uname().release
    headers = Path('/lib/modules') / release / 'build'
    if not headers.is_dir():
        raise RuntimeError(f'Нет каталога сборки для ядра {release}. Проверьте kernel-devel.')
    reference = vermagic('bitland_mifs_wmi')
    with tempfile.TemporaryDirectory(prefix='tm2121-', dir='/tmp') as tmp:
        build = Path(tmp) / 'funr'
        build.mkdir()
        for source in ('Makefile', 'tm2121-funr.c'):
            shutil.copyfile(DRIVER / 'funr' / source, build / source)
        shutil.copyfile(DRIVER / 'tm2121-profile.h', build.parent / 'tm2121-profile.h')
        subprocess.run(['/usr/bin/make', '-C', headers, f'M={build}', 'W=1', 'modules'],
                       check=True)
        module = build / 'tm2121-funr.ko'
        if not reference or reference.split()[0] != release or vermagic(module) != reference:
            raise RuntimeError('vermagic не совпадает с текущим ядром и штатным Bitland.')
        print(f'DMI и BIOS совпадают. Сборка проверена, vermagic {reference}', flush=True)
        if load:
            subprocess.run(['/usr/bin/pkexec', '/usr/bin/insmod', module], check=True)
            print('Модуль загружен до перезагрузки или ручной выгрузки.', flush=True)
