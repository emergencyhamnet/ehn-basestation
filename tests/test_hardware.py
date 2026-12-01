from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ehn_basestation.hardware.collector import collect_sample, write_meshcore_telemetry_snapshot, write_snapshot
from ehn_basestation.hardware.sensors import adc_voltage, crc8, read_ads1015, read_lps22hh
from ehn_basestation.hardware.snapshot import MEASUREMENTS, read_hardware_snapshot
from ehn_basestation.hardware.telemetry import encode_meshtastic_telemetry, project_meshtastic_telemetry


class HardwareSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'sensors.json'
        self.now = datetime.now(timezone.utc)
        self.payload = {
            'schema_version': 1, 'sampled_at': self.now.isoformat(), 'interval_seconds': 10,
            'measurements': {key: {'value': 0, 'valid': True} for key in MEASUREMENTS},
        }

    def read(self):
        self.path.write_text(json.dumps(self.payload), encoding='utf-8')
        return read_hardware_snapshot(self.path, now=self.now)

    def test_missing_sampler_is_unavailable(self):
        self.assertFalse(read_hardware_snapshot(self.path)['available'])

    def test_valid_zero_is_not_missing(self):
        result = self.read()
        self.assertEqual(result['status'], 'healthy')
        self.assertEqual(result['measurements'][6]['value'], 0)

    def test_stale_readings_are_not_returned_as_current_values(self):
        self.payload['sampled_at'] = (self.now - timedelta(seconds=31)).isoformat()
        result = self.read()
        self.assertEqual(result['status'], 'stale')
        self.assertTrue(all(row['value'] is None for row in result['measurements']))

    def test_partial_failure_keeps_other_sensor_readings(self):
        self.payload['measurements']['temperature_c'] = {'valid': False, 'error': 'CRC mismatch'}
        result = self.read()
        self.assertEqual(result['status'], 'degraded')
        self.assertIsNone(result['measurements'][0]['value'])
        self.assertTrue(result['measurements'][4]['valid'])

    def test_nonfinite_and_boolean_values_are_unavailable(self):
        for value in (float('nan'), float('inf'), True):
            with self.subTest(value=value):
                self.payload['measurements']['temperature_c'] = {'value': value, 'valid': True}
                self.assertIsNone(self.read()['measurements'][0]['value'])

    def test_future_clock_is_rejected(self):
        self.payload['sampled_at'] = (self.now + timedelta(minutes=1)).isoformat()
        self.assertFalse(self.read()['available'])

    def test_invalid_snapshot_is_unavailable(self):
        self.path.write_text('{', encoding='utf-8')
        self.assertFalse(read_hardware_snapshot(self.path)['available'])

    def test_crc_and_signed_adc_conversion(self):
        self.assertEqual(crc8(bytes.fromhex('beef')), 0x92)
        self.assertEqual(adc_voltage(bytes.fromhex('4000')), 2.048)
        self.assertEqual(adc_voltage(bytes.fromhex('8000')), -4.096)

    def test_collection_scales_voltages_and_isolates_sensor_failure(self):
        with patch('ehn_basestation.hardware.collector.read_sht40', side_effect=OSError('offline')), \
                patch('ehn_basestation.hardware.collector.read_lps22hh', return_value={'pressure_hpa': 1011, 'pressure_temperature_c': 41}), \
                patch('ehn_basestation.hardware.collector.read_ads1015', return_value={'vin_v': 2.5, 'vout_v': 2.5, 'aux_v': 0, 'vbat_v': 1.2}):
            payload = collect_sample(None)
        self.assertFalse(payload['measurements']['temperature_c']['valid'])
        self.assertEqual(payload['measurements']['vin_v']['value'], 5)
        self.assertEqual(payload['measurements']['vbat_v']['value'], 4.2)
        self.assertEqual(payload['measurements']['aux_v']['value'], 0)

    def test_pressure_read_failure_restores_configuration(self):
        def read(bus, address, register, length):
            if register == 0x0F:
                return bytes([0xB3])
            if register == 0x10:
                return bytes([0])
            if register == 0x11:
                return bytes([0x10])
            if register == 0x27:
                return bytes([3])
            raise OSError('Data read failed')

        with patch('ehn_basestation.hardware.sensors.read_register', side_effect=read), \
                patch('ehn_basestation.hardware.sensors.write_register') as write:
            with self.assertRaisesRegex(OSError, 'Data read failed'):
                read_lps22hh(None)
        self.assertEqual(write.call_args_list[-2].args, (None, 0x5C, 0x11, bytes([0x10])))
        self.assertEqual(write.call_args_list[-1].args, (None, 0x5C, 0x10, bytes([0])))

    def test_invalid_adc_output_restores_configuration_without_starting_conversion(self):
        with patch('ehn_basestation.hardware.sensors.read_register', side_effect=[
            bytes.fromhex('8583'), bytes.fromhex('8000'), bytes.fromhex('0011'),
        ]), patch('ehn_basestation.hardware.sensors.write_register') as write:
            with self.assertRaisesRegex(ValueError, '12-bit format'):
                read_ads1015(None)
        self.assertEqual(write.call_args_list[-1].args, (None, 0x48, 1, bytes.fromhex('0583')))

    def test_atomic_writer_produces_readable_snapshot_without_temporary_files(self):
        write_snapshot(self.path, self.payload)
        self.assertEqual(read_hardware_snapshot(self.path, now=self.now)['status'], 'healthy')
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_optional_meshcore_snapshot_uses_native_key_value_contract_and_omits_invalid(self):
        path = self.path.parent / 'meshcore-telemetry.env'
        self.payload['measurements']['temperature_c'] = {'value': 20.25, 'valid': True}
        self.payload['measurements']['humidity_pct'] = {'value': None, 'valid': False}
        self.payload['measurements']['pressure_hpa'] = {'value': 1009.5, 'valid': True}
        self.payload['measurements']['vbat_v'] = {'value': 4.1, 'valid': True}
        self.payload['measurements']['vin_v'] = {'value': 5.0, 'valid': True}

        write_meshcore_telemetry_snapshot(path, self.payload)

        rows = dict(line.split('=', 1) for line in path.read_text(encoding='utf-8').splitlines())
        self.assertEqual(rows['timestamp_unix'], str(int(self.now.timestamp())))
        self.assertEqual(rows['temperature_c'], '20.25')
        self.assertNotIn('humidity_pct', rows)
        self.assertEqual(rows['pressure_hpa'], '1009.5')
        self.assertEqual(rows['vbat_v'], '4.1')
        self.assertNotIn('vin_v', rows)
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_http_hardware_route_never_opens_gateway_or_sensor_connections(self):
        from ehn_basestation.app.workbench_server import WorkbenchHandler

        root = Path(self.temp.name)
        write_snapshot(root / 'hardware' / 'sensors.json', self.payload)
        handler = WorkbenchHandler.__new__(WorkbenchHandler)
        handler.server = SimpleNamespace(config=SimpleNamespace(settings=SimpleNamespace(instance_root=root)))
        handler.path = '/api/hardware'
        handler._log_http_access = Mock()
        handler.respond_json = Mock()
        with patch('ehn_basestation.app.workbench_server.MeshCoreRuntimeClient.from_settings', side_effect=AssertionError('Gateway access')):
            handler.do_GET()
        self.assertEqual(handler.respond_json.call_args.args[0]['status'], 'healthy')


class MeshtasticTelemetryProjectionTests(unittest.TestCase):
    def setUp(self):
        self.sampled_at = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)
        self.snapshot = {
            'available': True,
            'status': 'healthy',
            'sampled_at': self.sampled_at.isoformat(),
            'measurements': [
                {'id': 'temperature_c', 'value': 21.5, 'valid': True},
                {'id': 'humidity_pct', 'value': 48.0, 'valid': True},
                {'id': 'pressure_hpa', 'value': 1009.4, 'valid': True},
                {'id': 'pressure_temperature_c', 'value': 22.0, 'valid': True},
                {'id': 'vbat_v', 'value': 4.1, 'valid': True},
                {'id': 'vin_v', 'value': 5.0, 'valid': True},
                {'id': 'vout_v', 'value': 5.1, 'valid': True},
                {'id': 'aux_v', 'value': 0.0, 'valid': True},
            ],
        }

    def test_projection_maps_environment_and_station_voltage_channels(self):
        result = project_meshtastic_telemetry(self.snapshot)

        self.assertEqual(result.sampled_at_unix, int(self.sampled_at.timestamp()))
        self.assertEqual(result.environment, {
            'temperature': 21.5,
            'relative_humidity': 48.0,
            'barometric_pressure': 1009.4,
        })
        self.assertEqual(result.power_voltages, {1: 4.1, 2: 5.0, 3: 5.1, 4: 0.0})

    def test_invalid_partial_readings_are_omitted_but_valid_zero_is_kept(self):
        self.snapshot['status'] = 'degraded'
        self.snapshot['measurements'][0] = {'id': 'temperature_c', 'value': float('nan'), 'valid': True}
        self.snapshot['measurements'][1] = {'id': 'humidity_pct', 'value': True, 'valid': True}

        result = project_meshtastic_telemetry(self.snapshot)

        self.assertNotIn('temperature', result.environment)
        self.assertNotIn('relative_humidity', result.environment)
        self.assertEqual(result.power_voltages[4], 0.0)

    def test_stale_or_empty_snapshots_are_rejected(self):
        self.snapshot['status'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'unavailable or stale'):
            project_meshtastic_telemetry(self.snapshot)

        self.snapshot['status'] = 'degraded'
        self.snapshot['measurements'] = []
        with self.assertRaisesRegex(ValueError, 'no valid telemetry'):
            project_meshtastic_telemetry(self.snapshot)

    def test_encoder_builds_separate_native_environment_and_power_packets(self):
        projection = project_meshtastic_telemetry(self.snapshot)

        packets = encode_meshtastic_telemetry(projection)

        self.assertEqual([kind for kind, _ in packets], ['environment', 'power'])
        environment = packets[0][1]
        self.assertEqual(environment.time, int(self.sampled_at.timestamp()))
        self.assertEqual(environment.WhichOneof('variant'), 'environment_metrics')
        self.assertEqual(environment.environment_metrics.temperature, 21.5)
        power = packets[1][1]
        self.assertEqual(power.WhichOneof('variant'), 'power_metrics')
        self.assertAlmostEqual(power.power_metrics.ch1_voltage, 4.1, places=5)
        self.assertEqual(power.power_metrics.ch4_voltage, 0.0)


if __name__ == '__main__':
    unittest.main()