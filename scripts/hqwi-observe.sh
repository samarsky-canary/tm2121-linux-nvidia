#!/usr/bin/env bash
set -euo pipefail

# stdout carries JSONL, stderr carries the trace, live table hashes and errors.
seconds=${1:-600}
if [[ $# -gt 1 || ! $seconds =~ ^[1-9][0-9]{0,3}$ ]]; then
    printf '%s\n' 'Укажите длительность наблюдения в секундах.' >&2
    exit 2
fi

tracefs=/sys/kernel/tracing
group=tm2121_hqwi_$$
instance=$tracefs/instances/$group
probes=()
mkdir -- "$instance"

cleanup() {
    local probe
    local status=0

    printf '0\n' > "$instance/tracing_on" || status=1
    cat "$instance/trace" >&2 || status=1
    rmdir -- "$instance" || status=1
    for probe in "${probes[@]}"; do
        printf -- '-:%s/%s\n' "$group" "$probe" >> "$tracefs/kprobe_events" || status=1
    done
    if (( status != 0 )); then
        printf 'Ошибка очистки трассировки %s.\n' "$group" >&2
    fi
    return "$status"
}
trap 'status=$?; cleanup || status=1; exit "$status"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

printf '0\n' > "$instance/tracing_on"
printf 'boot\n' > "$instance/trace_clock"
sha256sum /sys/firmware/acpi/tables/DSDT /sys/firmware/acpi/tables/SSDT3 >&2

# ACPICA x86_64: the four-byte NameSeg starts at offset 12 in the namespace node.
printf 'p:%s/queue acpi_ev_queue_notify_request node=+12($arg1):x32 value=$arg2:x32\n' \
    "$group" >> "$tracefs/kprobe_events"
probes+=(queue)
printf 'p:%s/nvidia nvidia:nv_acpi_nvpcf_event value=$arg2:x32\n' \
    "$group" >> "$tracefs/kprobe_events"
probes+=(nvidia)

# NPCF/PEGP 0xc0, WMID 0x20, and IETM 0x88 for the CPU path.
printf '%s\n' '((node == 0x4643504e || node == 0x50474550) && value == 0xc0) || (node == 0x44494d57 && value == 0x20) || (node == 0x4d544549 && value == 0x88)' \
    > "$instance/events/$group/queue/filter"
printf 'value == 0xc0\n' > "$instance/events/$group/nvidia/filter"
printf '1\n' > "$instance/events/$group/enable"
printf '1\n' > "$instance/tracing_on"

python3 -B "$(dirname -- "$0")/funr-profiles.py" --events "$seconds" --poll
