from __future__ import annotations

from dataclasses import asdict, dataclass
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any


_CALLSIGN_RE = re.compile(r"^[A-Z0-9]{1,6}$")
_AUDIO_DEVICE_RE = re.compile(r"^[A-Za-z0-9_.,:/+-]{1,128}$")
_SERIAL_PORT_RE = re.compile(r"^COM[1-9][0-9]{0,2}$", re.IGNORECASE)
_MODEM_PROFILES = {
    "300-afsk": 300,
    "1200-afsk": 1200,
    "2400-qpsk": 2400,
    "4800-8psk": 4800,
    "9600-g3ruh": 9600,
    "19200-g3ruh": 19200,
}
_PTT_MODES = {"vox", "serial_rts", "serial_dtr"}
_KISS_TRANSPORTS = {"tcp", "serial"}
# Dire Wolf stores LOGDIR in a fixed 80-byte buffer.
_MAX_DIREWOLF_LOGDIR_LENGTH = 79
_CONFIG_KEYS = {
    "callsign",
    "ssid",
    "latitude",
    "longitude",
    "frequency_mhz",
    "audio_input_device",
    "audio_output_device",
    "modem_profile",
    "tx_delay",
    "kiss_host",
    "kiss_port",
    "kiss_transport",
    "serial_port",
    "serial_baudrate",
    "serial_hardware_id",
    "raw_frame_logging",
    "direwolf_executable",
    "radio_frequency_checked",
    "ptt_vox_path_checked",
    "ptt_mode",
    "ptt_serial_port",
    "position_beacon_enabled",
    "position_beacon_interval_minutes",
    "position_beacon_comment",
    "message_tx_enabled",
    "auto_ack_enabled",
}


@dataclass(frozen=True, slots=True)
class GatewayConfig:
    callsign: str = ""
    ssid: int = 0
    latitude: float | None = None
    longitude: float | None = None
    frequency_mhz: float | None = None
    audio_input_device: str = "AB13X"
    audio_output_device: str = "null"
    modem_profile: str = "1200-afsk"
    tx_delay: int | None = None
    kiss_host: str = "127.0.0.1"
    kiss_port: int = 8001
    kiss_transport: str = "tcp"
    serial_port: str = ""
    serial_baudrate: int = 115200
    serial_hardware_id: str = ""
    raw_frame_logging: bool = True
    direwolf_executable: str = ""
    radio_frequency_checked: bool = False
    ptt_vox_path_checked: bool = False
    ptt_mode: str = "vox"
    ptt_serial_port: str = ""
    position_beacon_enabled: bool = False
    position_beacon_interval_minutes: int = 10
    position_beacon_comment: str = "EHN APRS Gateway"
    message_tx_enabled: bool = False
    auto_ack_enabled: bool = False

    @classmethod
    def from_payload(cls, payload: Any) -> GatewayConfig:
        if not isinstance(payload, dict):
            raise ValueError("Configuration must be a JSON object.")
        unknown = set(payload) - _CONFIG_KEYS
        if unknown:
            raise ValueError(f"Unknown configuration fields: {', '.join(sorted(unknown))}.")

        callsign = _text(payload.get("callsign", ""), "Callsign", maximum=9).upper()
        if callsign and not _CALLSIGN_RE.fullmatch(callsign):
            raise ValueError("Callsign must be 1 to 6 letters or digits, without an SSID.")

        ssid = payload.get("ssid", 0)
        if isinstance(ssid, bool) or not isinstance(ssid, int) or not 0 <= ssid <= 15:
            raise ValueError("SSID must be a whole number between 0 and 15.")

        latitude = _optional_number(payload.get("latitude"), "Latitude")
        longitude = _optional_number(payload.get("longitude"), "Longitude")
        if (latitude is None) != (longitude is None):
            raise ValueError("Latitude and longitude must be configured together.")
        if latitude is not None and not -90 <= latitude <= 90:
            raise ValueError("Latitude must be between -90 and 90.")
        if longitude is not None and not -180 <= longitude <= 180:
            raise ValueError("Longitude must be between -180 and 180.")

        frequency = _optional_number(payload.get("frequency_mhz"), "Configured radio frequency")
        if frequency is not None and frequency <= 0:
            raise ValueError("Configured radio frequency must be a positive number.")

        audio_input_device = _text(
            payload.get("audio_input_device", "AB13X"),
            "Audio input device",
            maximum=128,
        )
        if not _AUDIO_DEVICE_RE.fullmatch(audio_input_device):
            raise ValueError("Audio input device must be a Dire Wolf device identifier without spaces.")
        audio_output_device = _text(
            payload.get("audio_output_device", "null"),
            "Audio output device",
            maximum=128,
        )
        if not _AUDIO_DEVICE_RE.fullmatch(audio_output_device):
            raise ValueError("Audio output device must be a Dire Wolf device identifier without spaces.")
        modem_profile = payload.get("modem_profile", "1200-afsk")
        if not isinstance(modem_profile, str) or modem_profile not in _MODEM_PROFILES:
            raise ValueError("Select a supported Dire Wolf modem profile.")

        ptt_mode = payload.get("ptt_mode", "vox")
        if not isinstance(ptt_mode, str) or ptt_mode not in _PTT_MODES:
            raise ValueError("Select a PTT mode supported by this Windows Dire Wolf setup.")
        ptt_serial_port = _text(
            payload.get("ptt_serial_port", ""),
            "PTT serial port",
            maximum=6,
        ).upper()
        if ptt_serial_port and not _SERIAL_PORT_RE.fullmatch(ptt_serial_port):
            raise ValueError("PTT serial port must be a COM port, such as COM3.")
        if ptt_mode in {"serial_rts", "serial_dtr"} and not ptt_serial_port:
            raise ValueError("Enter the COM port used for serial PTT.")

        kiss_host = _text(payload.get("kiss_host", "127.0.0.1"), "KISS host", maximum=253)
        try:
            address = ipaddress.ip_address(kiss_host)
        except ValueError as exc:
            raise ValueError("KISS host must be a loopback IP address.") from exc
        if not address.is_loopback:
            raise ValueError("KISS host must be a loopback IP address.")

        kiss_port = payload.get("kiss_port", 8001)
        if isinstance(kiss_port, bool) or not isinstance(kiss_port, int) or not 1 <= kiss_port <= 65535:
            raise ValueError("KISS port must be a whole number between 1 and 65535.")
        kiss_transport = payload.get("kiss_transport", "tcp")
        if not isinstance(kiss_transport, str) or kiss_transport not in _KISS_TRANSPORTS:
            raise ValueError("KISS transport must be tcp or serial.")
        serial_port = _text(payload.get("serial_port", ""), "Serial KISS port", maximum=256)
        serial_baudrate = payload.get("serial_baudrate", 115200)
        if (
            isinstance(serial_baudrate, bool)
            or not isinstance(serial_baudrate, int)
            or not 1 <= serial_baudrate <= 4_000_000
        ):
            raise ValueError("Serial baud rate must be a whole number between 1 and 4000000.")
        serial_hardware_id = _text(
            payload.get("serial_hardware_id", ""), "Serial hardware identifier", maximum=512,
        )
        if kiss_transport == "serial" and not serial_port:
            raise ValueError("Select a serial port for Serial KISS.")

        radio_frequency_checked = _boolean(
            payload.get("radio_frequency_checked", False),
            "Radio frequency checklist",
        )
        direwolf_executable = _text(
            payload.get("direwolf_executable", ""),
            "Dire Wolf executable path",
            maximum=1024,
        )
        ptt_vox_path_checked = _boolean(
            payload.get("ptt_vox_path_checked", False),
            "PTT/VOX checklist",
        )
        position_beacon_enabled = _boolean(
            payload.get("position_beacon_enabled", False),
            "Position beacon",
        )
        position_beacon_interval_minutes = payload.get("position_beacon_interval_minutes", 10)
        position_beacon_comment = payload.get("position_beacon_comment", "EHN APRS Gateway")
        if (
            not isinstance(position_beacon_comment, str)
            or len(position_beacon_comment) > 43
            or any(not 32 <= ord(char) <= 126 or char in '"\\' for char in position_beacon_comment)
        ):
            raise ValueError("Position comment must be at most 43 printable ASCII characters without quotes or backslashes.")
        message_tx_enabled = _boolean(
            payload.get("message_tx_enabled", False),
            "Message transmission",
        )
        tx_delay = payload.get("tx_delay")
        if tx_delay is not None and (
            isinstance(tx_delay, bool) or not isinstance(tx_delay, int) or not 0 <= tx_delay <= 255
        ):
            raise ValueError("TX delay must be a whole number from 0 to 255 in 10 ms units, or null.")
        config = cls(
            callsign=callsign,
            ssid=ssid,
            latitude=latitude,
            longitude=longitude,
            frequency_mhz=frequency,
            audio_input_device=audio_input_device,
            audio_output_device=audio_output_device,
            modem_profile=modem_profile,
            tx_delay=tx_delay,
            kiss_host=str(address),
            kiss_port=kiss_port,
            kiss_transport=kiss_transport,
            serial_port=serial_port,
            serial_baudrate=serial_baudrate,
            serial_hardware_id=serial_hardware_id,
            raw_frame_logging=_boolean(payload.get("raw_frame_logging", True), "Raw frame logging"),
            direwolf_executable=direwolf_executable,
            radio_frequency_checked=radio_frequency_checked,
            ptt_vox_path_checked=ptt_vox_path_checked,
            ptt_mode=ptt_mode,
            ptt_serial_port=ptt_serial_port,
            position_beacon_enabled=position_beacon_enabled,
            position_beacon_interval_minutes=position_beacon_interval_minutes,
            position_beacon_comment=position_beacon_comment,
            message_tx_enabled=message_tx_enabled,
            auto_ack_enabled=_boolean(payload.get("auto_ack_enabled", False), "Automatic ACKs"),
        )
        _validate_position_beacon(config)
        _validate_message_tx(config)
        return config

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def station_address(self) -> str | None:
        if not self.callsign:
            return None
        return f"{self.callsign}-{self.ssid}" if self.ssid else self.callsign


def direwolf_logdir_problem(directory: Path) -> str | None:
    """Return why Dire Wolf cannot use this LOGDIR value, or None when it is usable."""
    text = str(directory)
    if any(character.isspace() for character in text) or '"' in text:
        return "Packet log directory path contains spaces or quotes, which Dire Wolf cannot parse."
    if len(text) > _MAX_DIREWOLF_LOGDIR_LENGTH:
        return f"Packet log directory path is longer than {_MAX_DIREWOLF_LOGDIR_LENGTH} characters."
    return None


def render_direwolf_config(config: GatewayConfig, *, packet_log_dir: Path | None = None) -> str:
    if config.station_address is None:
        raise ValueError("Set a valid gateway callsign before generating the Dire Wolf configuration.")
    _validate_position_beacon(config)
    modem_rate = _MODEM_PROFILES[config.modem_profile]
    ptt_line = {
        "serial_rts": "RTS",
        "serial_dtr": "DTR",
    }.get(config.ptt_mode)
    ptt_directive = (
        f"PTT {config.ptt_serial_port} {ptt_line}\n"
        if ptt_line is not None
        else ""
    )
    tx_delay_directive = f"TXDELAY {config.tx_delay}\n" if config.tx_delay is not None else ""
    beacon_directive = ""
    if config.position_beacon_enabled:
        latitude = _format_aprs_coordinate(config.latitude, 2, "N", "S")
        longitude = _format_aprs_coordinate(config.longitude, 3, "E", "W")
        beacon_directive = (
            f'PBEACON delay=0:30 every={config.position_beacon_interval_minutes}:00 '
            f'symbol="-" lat={latitude} long={longitude} comment="{config.position_beacon_comment}"\n'
        )
    logdir_directive = ""
    if packet_log_dir is not None and direwolf_logdir_problem(packet_log_dir) is None:
        logdir_directive = f"LOGDIR {packet_log_dir}\n"
    return (
        "# Generated by the standalone EHN APRS Gateway setup UI.\n"
        "# Restrict the KISS TCP port with the host firewall; Dire Wolf may bind it on all interfaces.\n"
        "# VOX mode leaves PTT to the radio; serial mode controls the selected COM-port line.\n"
        "# Digipeater and IGate directives are not generated by this setup profile.\n"
        f"ADEVICE {config.audio_input_device} {config.audio_output_device}\n"
        "CHANNEL 0\n"
        f"MYCALL {config.station_address}\n"
        f"MODEM {modem_rate}\n"
        f"{ptt_directive}"
        f"{tx_delay_directive}"
        f"{beacon_directive}"
        f"{logdir_directive}"
        "AGWPORT 0\n"
        f"KISSPORT {config.kiss_port}\n"
    )


def _validate_position_beacon(config: GatewayConfig) -> None:
    if (
        isinstance(config.position_beacon_interval_minutes, bool)
        or not isinstance(config.position_beacon_interval_minutes, int)
        or not 5 <= config.position_beacon_interval_minutes <= 1440
    ):
        raise ValueError("Position beacon interval must be a whole number between 5 and 1440 minutes.")
    if not config.position_beacon_enabled:
        return
    if config.latitude is None or config.longitude is None:
        raise ValueError("Configure both latitude and longitude before enabling the position beacon.")
    if not config.station_address:
        raise ValueError("Set the gateway callsign before enabling the position beacon.")
    if config.kiss_transport == "tcp" and config.audio_output_device.lower() == "null":
        raise ValueError("Select the radio interface audio output before enabling the position beacon.")
    if config.frequency_mhz is None or not config.radio_frequency_checked:
        raise ValueError("Set the radio frequency and confirm it is checked before enabling the position beacon.")
    if config.kiss_transport == "tcp" and not config.ptt_vox_path_checked:
        raise ValueError("Confirm the audio/PTT path before enabling the position beacon.")


def _validate_message_tx(config: GatewayConfig) -> None:
    if not (config.message_tx_enabled or config.auto_ack_enabled):
        return
    if not config.callsign:
        raise ValueError("Set the gateway callsign before enabling message transmission.")
    if config.kiss_transport == "tcp" and config.audio_output_device.lower() == "null":
        raise ValueError("Select the radio interface audio output before enabling message transmission.")
    if config.frequency_mhz is None or not config.radio_frequency_checked:
        raise ValueError("Set the radio frequency and confirm it is checked before enabling message transmission.")
    if config.kiss_transport == "tcp" and not config.ptt_vox_path_checked:
        raise ValueError("Confirm the audio/PTT path before enabling message transmission.")


def _format_aprs_coordinate(value: float | None, degree_width: int, positive: str, negative: str) -> str:
    if value is None:
        raise ValueError("Position beacon coordinates are required.")
    degrees = int(abs(value))
    minutes = round((abs(value) - degrees) * 60, 2)
    if minutes >= 60:
        degrees += 1
        minutes = 0
    hemisphere = negative if value < 0 else positive
    return f"{degrees:0{degree_width}d}^{minutes:05.2f}{hemisphere}"


def _text(value: Any, label: str, *, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text.")
    result = value.strip()
    if len(result) > maximum or any(ord(char) < 32 or ord(char) == 127 for char in result):
        raise ValueError(f"{label} must be at most {maximum} characters and contain no control characters.")
    return result


def _optional_number(value: Any, label: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite.")
    return result


def _boolean(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be true or false.")
    return value


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> GatewayConfig:
        if not self.path.exists():
            return GatewayConfig()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read APRS Gateway configuration: {exc}") from exc
        if isinstance(payload, dict):
            old_key = "vox_ptt_rx_only_confirmed"
            if old_key in payload:
                payload = dict(payload)
                payload.setdefault("ptt_vox_path_checked", payload.pop(old_key))
        try:
            return GatewayConfig.from_payload(payload)
        except ValueError as exc:
            raise RuntimeError(f"Stored APRS Gateway configuration is invalid: {exc}") from exc

    def save(self, payload: Any) -> GatewayConfig:
        config = GatewayConfig.from_payload(payload)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary_path = Path(file.name)
                json.dump(config.as_dict(), file, indent=2)
                file.write("\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_path, self.path)
        except OSError as exc:
            raise RuntimeError(f"Could not save APRS Gateway configuration: {exc}") from exc
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()
        return config
