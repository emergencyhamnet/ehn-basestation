from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any


ENVIRONMENT_FIELDS = {
    'temperature_c': 'temperature',
    'humidity_pct': 'relative_humidity',
    'pressure_hpa': 'barometric_pressure',
}
POWER_CHANNELS = {
    1: 'vbat_v',
    2: 'vin_v',
    3: 'vout_v',
    4: 'aux_v',
}


@dataclass(frozen=True, slots=True)
class MeshtasticTelemetryProjection:
    sampled_at_unix: int
    environment: dict[str, float]
    power_voltages: dict[int, float]


def project_meshtastic_telemetry(snapshot: dict[str, Any]) -> MeshtasticTelemetryProjection:
    if not snapshot.get('available') or snapshot.get('status') == 'stale':
        raise ValueError(str(snapshot.get('error') or 'Current sensor snapshot is unavailable or stale.'))

    sampled_at = datetime.fromisoformat(str(snapshot.get('sampled_at') or ''))
    if sampled_at.tzinfo is None:
        raise ValueError('Sensor snapshot timestamp must include a timezone.')
    sampled_at_unix = int(sampled_at.timestamp())
    environment: dict[str, float] = {}
    voltages: dict[int, float] = {}
    readings = {
        str(row.get('id')): row
        for row in snapshot.get('measurements', [])
        if isinstance(row, dict)
    }

    def valid_value(measurement_id: str) -> float | None:
        row = readings.get(measurement_id, {})
        value = row.get('value')
        if row.get('valid') is not True or isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None

    for measurement_id, field in ENVIRONMENT_FIELDS.items():
        value = valid_value(measurement_id)
        if value is not None:
            environment[field] = value
    for channel, measurement_id in POWER_CHANNELS.items():
        value = valid_value(measurement_id)
        if value is not None:
            voltages[channel] = value

    if not environment and not voltages:
        raise ValueError('Sensor snapshot contains no valid telemetry measurements.')
    return MeshtasticTelemetryProjection(sampled_at_unix, environment, voltages)


def encode_meshtastic_telemetry(
    projection: MeshtasticTelemetryProjection,
) -> list[tuple[str, Any]]:
    from meshtastic.protobuf import telemetry_pb2

    packets: list[tuple[str, Any]] = []
    if projection.environment:
        packet = telemetry_pb2.Telemetry(time=projection.sampled_at_unix)
        for field, value in projection.environment.items():
            setattr(packet.environment_metrics, field, value)
        packets.append(('environment', packet))

    if projection.power_voltages:
        packet = telemetry_pb2.Telemetry(time=projection.sampled_at_unix)
        for channel, value in projection.power_voltages.items():
            setattr(packet.power_metrics, f'ch{channel}_voltage', value)
        packets.append(('power', packet))
    return packets