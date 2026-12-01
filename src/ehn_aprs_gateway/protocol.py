from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any


_FEND = 0xC0
_FESC = 0xDB
_TFEND = 0xDC
_TFESC = 0xDD
_MAX_KISS_FRAME_BYTES = 512
_MAX_AX25_FRAME_BYTES = 330
_MAX_AX25_ADDRESSES = 10
_CALLSIGN_RE = re.compile(r"^[A-Z0-9]{1,6}$")
_APRS_CALLSIGN_RE = re.compile(r"^[A-Z0-9]{1,6}(?:-[0-9]{1,2})?$")
_POSITION_RE = re.compile(
    r"^(?P<lat_degrees>\d{2})(?P<lat_minutes>\d{2}\.\d{2})(?P<ns>[NS])"
    r"(?P<table>[/\\])(?P<lon_degrees>\d{3})(?P<lon_minutes>\d{2}\.\d{2})"
    r"(?P<ew>[EW])(?P<symbol>.)?(?P<comment>.*)$"
)


@dataclass(frozen=True, slots=True)
class KissFrame:
    port: int
    command: int
    payload: bytes


class KissStreamDecoder:
    def __init__(self) -> None:
        self._in_frame = False
        self._escaped = False
        self._discarding = False
        self._buffer = bytearray()
        self.malformed_count = 0

    def feed(self, data: bytes) -> list[KissFrame]:
        frames: list[KissFrame] = []
        for value in data:
            if value == _FEND:
                if self._in_frame and not self._discarding and self._buffer:
                    command = self._buffer[0]
                    frames.append(
                        KissFrame(
                            port=(command >> 4) & 0x0F,
                            command=command & 0x0F,
                            payload=bytes(self._buffer[1:]),
                        )
                    )
                self._in_frame = True
                self._escaped = False
                self._discarding = False
                self._buffer.clear()
                continue

            if not self._in_frame or self._discarding:
                continue
            if self._escaped:
                if value == _TFEND:
                    self._buffer.append(_FEND)
                elif value == _TFESC:
                    self._buffer.append(_FESC)
                else:
                    self.malformed_count += 1
                    self._discarding = True
                self._escaped = False
            elif value == _FESC:
                self._escaped = True
            else:
                self._buffer.append(value)

            if len(self._buffer) > _MAX_KISS_FRAME_BYTES:
                self.malformed_count += 1
                self._discarding = True
                self._buffer.clear()
        return frames


def _decode_ax25_address(address: bytes) -> tuple[str, bool, bool]:
    if len(address) != 7:
        raise ValueError("AX.25 address must be 7 bytes")
    callsign = bytes(value >> 1 for value in address[:6]).decode("ascii").strip().upper()
    if not _CALLSIGN_RE.fullmatch(callsign):
        raise ValueError("AX.25 address contains an invalid callsign")
    ssid_byte = address[6]
    ssid = (ssid_byte >> 1) & 0x0F
    formatted = f"{callsign}-{ssid}" if ssid else callsign
    return formatted, bool(ssid_byte & 0x80), bool(ssid_byte & 0x01)


def decode_ax25_ui_frame(frame: bytes) -> tuple[str, str, list[str], str]:
    if len(frame) > _MAX_AX25_FRAME_BYTES:
        raise ValueError("AX.25 frame exceeds the 330-byte limit")
    addresses: list[tuple[str, bool]] = []
    offset = 0
    for _ in range(_MAX_AX25_ADDRESSES):
        if offset + 7 > len(frame):
            raise ValueError("AX.25 frame has an incomplete address")
        formatted, repeated, is_last = _decode_ax25_address(frame[offset : offset + 7])
        addresses.append((formatted, repeated))
        offset += 7
        if is_last:
            break
    else:
        raise ValueError("AX.25 frame has too many addresses")

    if len(addresses) < 2:
        raise ValueError("AX.25 frame must include destination and source addresses")
    if offset + 2 > len(frame):
        raise ValueError("AX.25 UI frame is missing control or PID")
    if frame[offset] != 0x03 or frame[offset + 1] != 0xF0:
        raise ValueError("AX.25 frame is not an APRS UI frame")

    destination = addresses[0][0]
    source = addresses[1][0]
    path = [f"{address}{'*' if repeated else ''}" for address, repeated in addresses[2:]]
    information = frame[offset + 2 :].decode("ascii", errors="replace")
    return source, destination, path, information


def _encode_ax25_address(address: str, *, last: bool, command: bool = False) -> bytes:
    normalized = normalize_aprs_address(address)
    callsign, _, suffix = normalized.partition("-")
    ssid = int(suffix) if suffix else 0
    ssid_byte = 0x60 | (ssid << 1) | (0x80 if command else 0) | (0x01 if last else 0)
    return bytes(ord(character) << 1 for character in callsign.ljust(6)) + bytes([ssid_byte])


def encode_ax25_ui_frame(source: str, destination: str, path: list[str], information: str) -> bytes:
    if len(path) > _MAX_AX25_ADDRESSES - 2:
        raise ValueError("AX.25 path has too many digipeaters")
    try:
        payload = information.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("APRS information field must be ASCII") from exc
    frame = _encode_ax25_address(destination, last=False, command=True)
    frame += _encode_ax25_address(source, last=not path)
    for index, hop in enumerate(path):
        frame += _encode_ax25_address(hop, last=index == len(path) - 1)
    frame += bytes([0x03, 0xF0]) + payload
    if len(frame) > _MAX_AX25_FRAME_BYTES:
        raise ValueError("AX.25 frame exceeds the 330-byte limit")
    return frame


def encode_kiss_data_frame(payload: bytes, *, port: int = 0) -> bytes:
    if not 0 <= port <= 15:
        raise ValueError("KISS port must be between 0 and 15")
    escaped = bytearray()
    for value in payload:
        if value == _FEND:
            escaped += bytes([_FESC, _TFEND])
        elif value == _FESC:
            escaped += bytes([_FESC, _TFESC])
        else:
            escaped.append(value)
    return bytes([_FEND, (port << 4) & 0xF0]) + bytes(escaped) + bytes([_FEND])


def format_aprs_message(addressee: str, text: str, message_id: str | None) -> str:
    normalized = normalize_aprs_address(addressee)
    validate_aprs_message_text(text)
    if message_id is not None and not re.fullmatch(r"[A-Za-z0-9]{1,5}", message_id):
        raise ValueError("APRS message ID must be 1 to 5 letters or digits.")
    suffix = f"{{{message_id}" if message_id is not None else ""
    return f":{normalized:<9}:{text}{suffix}"


def format_aprs_position(
    latitude: float, longitude: float, comment: str, *, symbol_table: str = "/", symbol: str = "-",
) -> str:
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("APRS position coordinates are out of range.")
    if not isinstance(comment, str) or len(comment) > 43:
        raise ValueError("Position comment must be at most 43 characters.")
    if any(ord(character) < 32 or ord(character) > 126 for character in comment):
        raise ValueError("Position comment must be printable ASCII.")
    if len(symbol_table) != 1 or len(symbol) != 1:
        raise ValueError("APRS symbol table and symbol must each be one character.")
    latitude_text = _format_position_coordinate(latitude, 2, "N", "S")
    longitude_text = _format_position_coordinate(longitude, 3, "E", "W")
    return f"!{latitude_text}{symbol_table}{longitude_text}{symbol}{comment}"


def validate_aprs_message_text(text: str) -> None:
    if not 1 <= len(text) <= 67:
        raise ValueError("APRS message text must be 1 to 67 characters.")
    if any(ord(character) < 32 or ord(character) > 126 for character in text):
        raise ValueError("APRS message text must be printable ASCII.")
    if any(character in text for character in "{|~"):
        raise ValueError("APRS message text cannot contain {, |, or ~.")


def ax25_ui_frame_to_tnc2(frame: bytes) -> tuple[str, list[str], str]:
    source, destination, path, information = decode_ax25_ui_frame(frame)
    route = f"{destination},{','.join(path)}" if path else destination
    return f"{source}>{route}:{information}", path, information


def _coordinate(degrees_text: str, minutes_text: str, hemisphere: str, maximum: int) -> float | None:
    degrees = int(degrees_text)
    minutes = float(minutes_text)
    if minutes >= 60 or degrees > maximum or (degrees == maximum and minutes > 0):
        return None
    coordinate = degrees + minutes / 60
    return -coordinate if hemisphere in {"S", "W"} else coordinate


def _format_position_coordinate(
    value: float, degree_width: int, positive: str, negative: str,
) -> str:
    degrees = int(abs(value))
    minutes = round((abs(value) - degrees) * 60, 2)
    if minutes >= 60:
        degrees += 1
        minutes = 0
    return f"{degrees:0{degree_width}d}{minutes:05.2f}{negative if value < 0 else positive}"


def normalize_aprs_address(address: str) -> str:
    value = address.strip().upper()
    if not _APRS_CALLSIGN_RE.fullmatch(value):
        raise ValueError("Invalid APRS callsign/SSID.")
    callsign, separator, suffix = value.partition("-")
    ssid = int(suffix) if separator else 0
    if ssid > 15:
        raise ValueError("APRS SSID must be between 0 and 15.")
    return f"{callsign}-{ssid}" if ssid else callsign


def classify_aprs_message(information: str, station_address: str) -> dict[str, Any]:
    if not information.startswith(":"):
        return {"disposition": "observed", "filter_reason": "not_message"}
    rejected = {"disposition": "filtered", "filter_reason": "invalid_message"}
    if len(information) < 12 or information[10] != ":":
        return rejected
    try:
        addressee = normalize_aprs_address(information[1:10])
    except ValueError:
        return rejected
    body = information[11:]
    if not body or any(ord(character) < 32 or ord(character) > 126 for character in body):
        return rejected
    control = re.fullmatch(r"(ack|rej)([A-Za-z0-9]{1,5})", body)
    if control:
        return {
            "message_class": "ack" if control[1] == "ack" else "reject",
            "addressee": addressee, "message_id": control[2],
            "disposition": "filtered", "filter_reason": "protocol_control",
        }
    text, separator, message_id = body.partition("{")
    if (
        not text or len(text) > 67 or "~" in text or "|" in text
        or (separator and not re.fullmatch(r"[A-Za-z0-9]{1,5}", message_id))
    ):
        return rejected
    directed = bool(station_address) and addressee == normalize_aprs_address(station_address)
    return {
        "message_class": "message", "addressee": addressee,
        "message_text": text, "message_id": message_id if separator else None,
        "disposition": "ehn_directed" if directed else "filtered",
        "filter_reason": "gateway_address" if directed else "other_addressee",
    }


def parse_aprs_position(line: str) -> dict[str, Any] | None:
    header, separator, information = str(line).strip().partition(":")
    if not separator or ">" not in header:
        return None
    callsign = header.split(">", 1)[0].strip().upper()
    if not _APRS_CALLSIGN_RE.fullmatch(callsign):
        return None

    packet_type = information[:1]
    position_timestamp = None
    if packet_type in {"!", "="}:
        position_text = information[1:]
    elif packet_type in {"/", "@"} and len(information) >= 8:
        position_timestamp = information[1:8]
        position_text = information[8:]
    else:
        return None

    match = _POSITION_RE.match(position_text)
    if match is None:
        return None
    latitude = _coordinate(match["lat_degrees"], match["lat_minutes"], match["ns"], 90)
    longitude = _coordinate(match["lon_degrees"], match["lon_minutes"], match["ew"], 180)
    if latitude is None or longitude is None:
        return None
    return {
        "event_type": "position_rx",
        "message_class": "position",
        "network": "aprs",
        "sender_endpoint": callsign,
        "station_callsign": callsign,
        "latitude": latitude,
        "longitude": longitude,
        "symbol_table": match["table"],
        "symbol_code": match["symbol"] or "",
        "comment": match["comment"].strip(),
        "position_timestamp": position_timestamp,
        "packet": str(line).strip(),
        "received_at_utc": datetime.now(timezone.utc).isoformat(),
    }
