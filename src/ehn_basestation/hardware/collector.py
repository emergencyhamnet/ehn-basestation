from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import signal
import tempfile
import threading
import time

from .sensors import read_ads1015, read_lps22hh, read_sht40
from .snapshot import MEASUREMENTS


def collect_sample(bus, *, interval: float = 10, scales: dict | None = None) -> dict:
    scales = scales or {'vin_v': 2, 'vout_v': 2, 'aux_v': 2, 'vbat_v': 3.5}
    readings = {}
    for source, reader in (('sht40', read_sht40), ('lps22hh', read_lps22hh), ('ads1015', read_ads1015)):
        try:
            values = reader(bus)
            for key, value in values.items():
                value *= scales.get(key, 1)
                if not math.isfinite(value):
                    raise ValueError('Non-finite sensor reading')
            for key, (_, _, measurement_source) in MEASUREMENTS.items():
                if measurement_source == source:
                    readings[key] = {'value': round(values[key] * scales.get(key, 1), 4), 'valid': True}
        except Exception as error:
            for key, (_, _, measurement_source) in MEASUREMENTS.items():
                if measurement_source == source:
                    readings[key] = {'value': None, 'valid': False, 'error': str(error)[:200]}
    return {
        'schema_version': 1, 'sampled_at': datetime.now(timezone.utc).isoformat(),
        'interval_seconds': interval, 'measurements': readings,
    }


def write_snapshot(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.sensors-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_meshcore_telemetry_snapshot(path: Path, payload: dict) -> None:
    sampled_at = datetime.fromisoformat(str(payload['sampled_at']))
    if sampled_at.tzinfo is None:
        raise ValueError('Snapshot timestamp must include a timezone')
    lines = [f'timestamp_unix={int(sampled_at.timestamp())}']
    for measurement_id in ('temperature_c', 'humidity_pct', 'pressure_hpa', 'vbat_v'):
        reading = payload.get('measurements', {}).get(measurement_id, {})
        value = reading.get('value') if reading.get('valid') is True else None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            continue
        lines.append(f'{measurement_id}={value}')

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.meshcore-telemetry-', dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write('\n'.join(lines) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> None:
    import fcntl
    from smbus2 import SMBus

    parser = argparse.ArgumentParser(description='Independent Pi HAT sensor sampler; no GPIO controls.')
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--meshcore-env-snapshot', type=Path)
    parser.add_argument('--interval', type=float, default=10)
    parser.add_argument('--bus', type=int, default=1)
    parser.add_argument('--once', action='store_true')
    for name, default in (('vin', 2), ('vout', 2), ('aux', 2), ('vbat', 3.5)):
        parser.add_argument('--' + name + '-scale', type=float, default=default)
    args = parser.parse_args()
    scales = {name + '_v': getattr(args, name + '_scale') for name in ('vin', 'vout', 'aux', 'vbat')}
    if not math.isfinite(args.interval) or not 1 <= args.interval <= 3600:
        parser.error('Interval must be between 1 and 3600 seconds')
    if any(not math.isfinite(value) or value <= 0 for value in scales.values()):
        parser.error('Voltage scale factors must be finite and positive')
    os.umask(0o077)
    args.snapshot.parent.mkdir(parents=True, exist_ok=True)
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    with args.snapshot.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        while not stopped.is_set():
            started = time.monotonic()
            with SMBus(args.bus) as bus:
                payload = collect_sample(bus, interval=args.interval, scales=scales)
            write_snapshot(args.snapshot, payload)
            if args.meshcore_env_snapshot is not None:
                write_meshcore_telemetry_snapshot(args.meshcore_env_snapshot, payload)
            if args.once:
                return
            stopped.wait(max(0, args.interval - (time.monotonic() - started)))


if __name__ == '__main__':
    main()