"""TM2121, Fedora 7.3.8. Staged observer, no service management or profile writes."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

TRACE = Path("/sys/kernel/tracing")
LOG = Path("/var/log/tm2121-boot")
FUNR = Path("/sys/kernel/tm2121_funr")
BITLAND = Path("/sys/bus/wmi/drivers/bitland-mifs-wmi")
BUILD_IDS = {
    "bitland_mifs_wmi": "ffe565cbc356f1abfe5ffe1d43df3fcd2bc81203fcf5d855e232c6e1deb9eecd",
    "wmi": "0a3fd0a8b91c8f8f49065f1cd3fd670b58cb9edb52d78a772826ebed18185980",
}
# x86-64: struct wmi_buffer { size_t length; void *data; }. No full WMI buffers.
PROBES = {
    "tm21_req": ("p", "bitland_mifs_wmi:laptop_profile_set option=$arg2:u32"),
    "tm21_ret": ("r", "bitland_mifs_wmi:laptop_profile_set status=$retval:s32"),
    "tm21_tx": ("p", "wmi:wmidev_invoke_procedure inst=$arg2:u8 method=$arg3:u32 "
                "size=+0($arg4):u64 head=+0(+8($arg4)):x32 val=+4(+8($arg4)):x8"),
    "tm21_resume": ("p", "bitland_mifs_wmi:bitland_mifs_wmi_resume"),
    "tm21_read": ("p", "tm2121_funr:stnm_show"),
    "tm21_notify": ("p", "acpi_ev_queue_notify_request node=+12($arg1):x32 code=$arg2:x32"),
}
FILTERS = {
    "tm21_tx": "inst == 0 && method == 1 && size == 32 && head == 0x0800fb00",
    "tm21_notify": "(node == 0x44494d57 && code == 0x20) || (node == 0x4d544549 && code == 0x88)",
}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def clock():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def read(path):
    return path.read_text().strip()


def optional(path):
    try:
        return read(path)
    except OSError as err:
        return f"errno={err.errno}"


def save(path, data):
    with path.open("x") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sample(stage, boot):
    start = clock()
    stnm = optional(FUNR / "stnm")
    end = clock()
    pid = optional(Path("/run/tuned/tuned.pid"))
    tids = []
    if pid.isdecimal():
        tids = sorted(p.name for p in Path(f"/proc/{pid}/task").glob("[0-9]*"))
    return dict(stage=stage, boot_id=boot, utc_ns=time.time_ns(), begin_ns=start,
                end_ns=end, stnm=stnm, mite=optional(FUNR / "mite"),
                ac=optional(Path("/sys/class/power_supply/ADP1/online")),
                mmio_uw=[optional(Path("/sys/class/powercap/intel-rapl-mmio:0") /
                                  f"constraint_{n}_power_limit_uw") for n in range(3)],
                tuned_pid=pid, tuned_tids=tids,
                suspended_ns=clock() - time.monotonic_ns())


def validate(point):
    require(point["stnm"] in ("0x01", "0x02", "0x03") and point["mite"] == "0x01"
            and point["ac"] == "1", f"Условия опыта не соблюдены: {point}")


def check_platform():
    require(os.uname().release == "7.3.8-300.fc45.x86_64", "Другое ядро")
    for _ in range(100):
        if list(BITLAND.glob("B60BFB48-3E5B-49E4-A0E9-8CFFE1B3434B-*")):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Управляющий GUID не привязан к Bitland")
    for module, digest in BUILD_IDS.items():
        note = Path("/sys/module") / module / "notes/.note.gnu.build-id"
        require(hashlib.sha256(note.read_bytes()).hexdigest() == digest, module)
    require(not Path("/sys/module/tm2121_hqwi").exists(), "Загружен HQWI")


def probe(command):
    with (TRACE / "kprobe_events").open("a") as out:
        out.write(command + "\n")


def cleanup(instance, names):
    errors = []
    for action in (lambda: (instance / "tracing_on").write_text("0\n"),
                   lambda: (instance / "events" / instance.name / "enable").write_text("0\n"),
                   instance.rmdir):
        try:
            action()
        except FileNotFoundError:
            pass
        except OSError as err:
            errors.append(str(err))
    for name in reversed(list(names)):
        try:
            probe(f"-:{instance.name}/{name}")
        except OSError as err:
            errors.append(str(err))
    require(not errors, errors)


def capture(instance, folder, stage):
    save(folder / f"{stage}.trace", (instance / "trace").read_text())
    stats = {p.parent.name: read(p) for p in (instance / "per_cpu").glob("cpu*/stats")}
    hits = [line for line in read(TRACE / "kprobe_profile").splitlines()
            if any(name in line for name in PROBES)]
    config = {name: read(instance / "events" / instance.name / name / "enable")
              for name in PROBES}
    filters = {name: read(instance / "events" / instance.name / name / "filter")
               for name in FILTERS}
    save(folder / f"{stage}.stats", json.dumps(dict(stats=stats, hits=hits,
         enabled=config, filters=filters, clock=read(instance / "trace_clock")), indent=2) + "\n")
    require(stats and all(v == "1" for v in config.values()), "Трасса неполна")


def record(instance, folder, stage, boot):
    require(read(instance / "tracing_on") == "1", "Трасса остановлена")
    if stage == "ready":
        initial = sample("settling", boot)
        validate(initial)
        require(initial["stnm"] == "0x01", "Не Balanced, опыт отменён")
        save(folder / "settling.json", json.dumps(initial) + "\n")
        time.sleep(20)
    point = sample(stage, boot)
    save(folder / f"{stage}.json", json.dumps(point) + "\n")
    print(json.dumps(point), flush=True)
    if stage == "end":
        (instance / "tracing_on").write_text("0\n")
    if stage in ("begin", "ready", "end"):
        capture(instance, folder, stage)
        require("tm21_read:" in read(folder / f"{stage}.trace"), "Нет контрольного чтения")
    if stage == "begin":
        return  # Keep observing even on unexpected AC/MITE or a failed early read.
    validate(point)
    if stage == "ready":
        require(point["stnm"] == "0x01", "Не Balanced, опыт отменён")


def begin(instance, folder, boot):
    check_platform()
    require(not (TRACE / "events" / instance.name).exists(), "Группа занята")
    folder.mkdir(mode=0o700)
    instance.mkdir()
    registered = []
    try:
        (instance / "tracing_on").write_text("0\n")
        (instance / "trace_clock").write_text("boot\n")
        for name, (kind, args) in PROBES.items():
            probe(f"{kind}:{instance.name}/{name} {args}")
            registered.append(name)
        events = instance / "events" / instance.name
        for name, expression in FILTERS.items():
            (events / name / "filter").write_text(expression + "\n")
        (events / "enable").write_text("1\n")
        (instance / "tracing_on").write_text("1\n")
        record(instance, folder, "begin", boot)
    except BaseException:
        cleanup(instance, registered)
        raise


def main():
    require(len(sys.argv) == 2 and sys.argv[1] in
            ("begin", "after-start", "ready", "before-stop", "end"), "Нужен этап")
    require(os.geteuid() == 0, "Требуются права для tracefs")
    os.umask(0o077)
    boot = read(Path("/proc/sys/kernel/random/boot_id"))
    instance = TRACE / "instances" / ("tm2121_" + boot[:8])
    folder = LOG / boot
    stage = sys.argv[1]
    if stage == "begin":
        begin(instance, folder, boot)
    elif stage == "end":
        require((folder / "begin.json").is_file() and instance.exists(), "Нет своего сеанса")
        try:
            record(instance, folder, stage, boot)
        finally:
            cleanup(instance, PROBES)
    else:
        record(instance, folder, stage, boot)


if __name__ == "__main__":
    main()
