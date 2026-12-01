from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path


MEASUREMENTS = {
    'temperature_c': ('Temperature', 'C', 'sht40'),
    'humidity_pct': ('Relative humidity', '%', 'sht40'),
    'pressure_hpa': ('Pressure', 'hPa', 'lps22hh'),
    'pressure_temperature_c': ('Pressure sensor temperature', 'C', 'lps22hh'),
    'vin_v': ('VIN', 'V', 'ads1015'),
    'vout_v': ('VOUT', 'V', 'ads1015'),
    'aux_v': ('AUX', 'V', 'ads1015'),
    'vbat_v': ('VBAT', 'V', 'ads1015'),
}


def read_hardware_snapshot(path: Path, *, now: datetime | None = None) -> dict:
    result = {
        'ok': True, 'available': False, 'status': 'unavailable',
        'sampled_at': None, 'age_seconds': None, 'interval_seconds': None,
        'measurements': [], 'error': None,
    }
    try:
        if path.stat().st_size > 65536:
            raise ValueError('Hardware snapshot is too large')
        payload = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(payload, dict) or payload.get('schema_version') != 1:
            raise ValueError('Unsupported hardware snapshot format')
        sampled = datetime.fromisoformat(payload['sampled_at'])
        if sampled.tzinfo is None:
            raise ValueError('Snapshot timestamp must include timezone')
        age = ((now or datetime.now(timezone.utc)) - sampled).total_seconds()
        interval = float(payload['interval_seconds'])
        if not math.isfinite(interval) or not 1 <= interval <= 3600 or age < -5:
            raise ValueError('Invalid snapshot timing')
        measurements = payload['measurements']
        if not isinstance(measurements, dict):
            raise ValueError('Invalid snapshot measurements')
    except FileNotFoundError:
        result['error'] = 'Hardware sampler is not available.'
        return result
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        result['error'] = 'Hardware snapshot cannot be read or validated.'
        return result

    stale = age > max(30, interval * 3)
    valid_count = 0
    for key, (label, unit, source) in MEASUREMENTS.items():
        reading = measurements.get(key)
        reading = reading if isinstance(reading, dict) else {}
        value = reading.get('value')
        valid = (
            reading.get('valid') is True
            and isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and not stale
        )
        valid_count += int(valid)
        result['measurements'].append({
            'id': key, 'label': label, 'unit': unit, 'source': source,
            'value': value if valid else None, 'valid': valid,
            'error': 'Reading is stale.' if stale else str(reading.get('error') or '')[:200] or None,
            'nominal': unit == 'V',
        })
    result.update({
        'available': True, 'sampled_at': sampled.isoformat(),
        'age_seconds': round(max(0, age), 1), 'interval_seconds': interval,
        'status': 'stale' if stale else 'healthy' if valid_count == len(MEASUREMENTS) else 'degraded',
    })
    return result