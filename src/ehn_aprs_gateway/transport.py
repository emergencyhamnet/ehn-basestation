from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
import socket
from threading import Event, Lock, RLock, Thread, current_thread
import time
from typing import Any, Protocol, cast

from ehn_aprs_gateway.protocol import KissFrame, KissStreamDecoder


class KissConnection(Protocol):
    def read(self, size: int = -1) -> bytes | None: ...
    def write(self, data: bytes, /) -> int | None: ...
    def close(self) -> None: ...


FrameHandler = Callable[[KissFrame], None]


class KissTransport:
    def __init__(self, *, reconnect_seconds: float = 1.0) -> None:
        self._reconnect_seconds = max(0.1, float(reconnect_seconds))
        self._lock = RLock()
        self._write_lock = Lock()
        self._stop_event = Event()
        self._thread: Thread | None = None
        self._connection: KissConnection | None = None
        self._frame_handler: FrameHandler | None = None
        self._malformed_handler: Callable[[int], None] | None = None
        self._status = "stopped"
        self._connected = False
        self._error: str | None = None
        self._reconnect_attempts = 0
        self._frames_received = 0
        self._frames_transmitted = 0
        self._write_attempts = 0
        self._last_received_at: str | None = None
        self._last_write_attempt_at: str | None = None
        self._last_write_at: str | None = None
        self._last_error_at: str | None = None
        self._last_connected_at: str | None = None

    def set_handlers(
        self,
        *,
        frame_handler: FrameHandler,
        malformed_handler: Callable[[int], None],
    ) -> None:
        with self._lock:
            self._frame_handler = frame_handler
            self._malformed_handler = malformed_handler

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._status = "connecting"
            self._error = None
            self._thread = Thread(target=self._run, name=f"aprs-{self.kind}-kiss", daemon=True)
            self._thread.start()

    def stop(self, *, timeout: float = 3.0) -> None:
        self._stop_event.set()
        with self._lock:
            connection = self._connection
        if connection is not None:
            self._interrupt(connection)
        thread = self._thread
        if thread is not None and thread is not current_thread():
            thread.join(timeout=max(0.0, timeout))
        with self._lock:
            self._thread = None
            self._connection = None
            self._connected = False
            self._status = "stopped"

    def send(self, frame: bytes) -> None:
        deadline = time.monotonic() + 2.0
        while True:
            with self._lock:
                if self._connected and self._connection is not None:
                    break
            if self._stop_event.is_set() or time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        with self._lock:
            connection = self._connection
            connected = self._connected
            self._write_attempts += 1
            self._last_write_attempt_at = _utc_now()
        if connection is None or not connected:
            raise OSError("KISS transport is not connected.")
        try:
            with self._write_lock:
                written = connection.write(frame)
                if written is not None and written != len(frame):
                    raise OSError(f"KISS transport wrote {written} of {len(frame)} bytes.")
        except (OSError, ValueError) as exc:
            self._disconnect(str(exc))
            raise
        with self._lock:
            self._frames_transmitted += 1
            self._last_write_at = _utc_now()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "transport": self.kind,
                "status": self._status,
                "connected": self._connected,
                "error": self._error,
                "reconnect_attempts": self._reconnect_attempts,
                "frames_received": self._frames_received,
                "frames_transmitted": self._frames_transmitted,
                "write_attempts": self._write_attempts,
                "last_received_at": self._last_received_at,
                "last_write_attempt_at": self._last_write_attempt_at,
                "last_write_at": self._last_write_at,
                "last_error_at": self._last_error_at,
                "last_connected_at": self._last_connected_at,
                "activity_available": self._thread is not None and self._thread.is_alive(),
                **self._connection_status(),
            }

    @property
    def kind(self) -> str:
        raise NotImplementedError

    def _open(self) -> KissConnection:
        raise NotImplementedError

    def _read(self, connection: KissConnection) -> bytes | None:
        return connection.read(4096)

    def _interrupt(self, connection: KissConnection) -> None:
        connection.close()

    def _connection_status(self) -> dict[str, Any]:
        return {}

    def _run(self) -> None:
        while not self._stop_event.is_set():
            connection: KissConnection | None = None
            try:
                connection = self._open()
                if self._stop_event.is_set():
                    connection.close()
                    break
                with self._lock:
                    self._connection = connection
                    self._connected = True
                    self._status = "connected"
                    self._error = None
                    self._last_connected_at = _utc_now()
                decoder = KissStreamDecoder()
                while not self._stop_event.is_set():
                    chunk = self._read(connection)
                    if chunk is None:
                        continue
                    if not chunk:
                        self._on_empty_read()
                        continue
                    malformed_before = decoder.malformed_count
                    frames = decoder.feed(chunk)
                    malformed_count = decoder.malformed_count - malformed_before
                    if malformed_count:
                        with self._lock:
                            handler = self._malformed_handler
                        if handler is not None:
                            handler(malformed_count)
                    for frame in frames:
                        with self._lock:
                            handler = self._frame_handler
                            self._frames_received += 1
                            self._last_received_at = _utc_now()
                        if handler is not None:
                            handler(frame)
            except (OSError, ValueError) as exc:
                if self._stop_event.is_set():
                    break
                self._set_error(str(exc) or exc.__class__.__name__)
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except OSError:
                        pass
                with self._lock:
                    if self._connection is connection:
                        self._connection = None
                    self._connected = False
            if not self._stop_event.is_set():
                with self._lock:
                    self._reconnect_attempts += 1
                    self._status = "reconnecting"
                self._stop_event.wait(self._reconnect_seconds)
        self._set_stopped()

    def _on_empty_read(self) -> None:
        return

    def _disconnect(self, error: str) -> None:
        with self._lock:
            connection = self._connection
        self._set_error(error)
        if connection is not None:
            self._interrupt(connection)

    def _set_error(self, error: str) -> None:
        with self._lock:
            self._status = "reconnecting"
            self._connected = False
            self._error = error
            self._last_error_at = _utc_now()

    def _set_stopped(self) -> None:
        with self._lock:
            self._status = "stopped"
            self._connected = False


class TcpSocketConnection:
    def __init__(self, connection: socket.socket) -> None:
        self.connection = connection

    def read(self, size: int = -1) -> bytes | None:
        try:
            return self.connection.recv(size)
        except socket.timeout:
            return None

    def write(self, data: bytes) -> int:
        self.connection.sendall(data)
        return len(data)

    def close(self) -> None:
        self.connection.close()


class TCPKissTransport(KissTransport):
    def __init__(self, *, host: str, port: int, reconnect_seconds: float = 1.0) -> None:
        super().__init__(reconnect_seconds=reconnect_seconds)
        if not 1 <= int(port) <= 65535:
            raise ValueError("KISS TCP port must be between 1 and 65535.")
        self.host = str(host)
        self.port = int(port)

    @property
    def kind(self) -> str:
        return "tcp"

    def _open(self) -> KissConnection:
        connection = socket.create_connection((self.host, self.port), timeout=0.5)
        connection.settimeout(0.5)
        return TcpSocketConnection(connection)

    def _on_empty_read(self) -> None:
        raise OSError("KISS TCP server closed the connection.")

    def _interrupt(self, connection: KissConnection) -> None:
        assert isinstance(connection, TcpSocketConnection)
        try:
            connection.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        connection.close()

    def _connection_status(self) -> dict[str, Any]:
        return {"host": self.host, "port": self.port, "endpoint": f"{self.host}:{self.port}"}


class SerialKissTransport(KissTransport):
    def __init__(
        self,
        *,
        port: str,
        baudrate: int = 115200,
        hardware_id: str | None = None,
        reconnect_seconds: float = 1.0,
        serial_factory: Callable[..., Any] | None = None,
    ) -> None:
        super().__init__(reconnect_seconds=reconnect_seconds)
        if not port.strip():
            raise ValueError("Serial KISS port is required.")
        if not 1 <= int(baudrate) <= 4_000_000:
            raise ValueError("Serial baud rate must be between 1 and 4000000.")
        self.port = str(port).strip()
        self.baudrate = int(baudrate)
        self.hardware_id = str(hardware_id).strip() if hardware_id else None
        self._active_port = self.port
        self._serial_factory = serial_factory
        self._hardware_description: str | None = None

    @property
    def kind(self) -> str:
        return "serial"

    def _open(self) -> KissConnection:
        selected = self._resolve_port()
        factory = self._serial_factory
        if factory is None:
            try:
                import serial
            except ImportError as exc:
                raise OSError(
                    "Serial KISS requires pyserial; install the ehn-basestation APRS dependencies."
                ) from exc
            factory = serial.Serial
        connection = factory(
            port=selected,
            baudrate=self.baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=0.5,
            write_timeout=2.0,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )
        with self._lock:
            self._active_port = selected
        return cast(KissConnection, connection)

    def _resolve_port(self) -> str:
        try:
            from serial.tools import list_ports
        except ImportError:
            return self.port
        available = {entry.device: entry for entry in list_ports.comports()}
        selected = available.get(self.port)
        if selected is not None and self.hardware_id and self.hardware_id not in {
            str(selected.hwid or "").strip(),
            str(selected.serial_number or "").strip(),
        }:
            selected = None
        if selected is None and self.hardware_id:
            selected = next(
                (
                    entry for entry in available.values()
                    if self.hardware_id in {
                        str(entry.hwid or "").strip(),
                        str(entry.serial_number or "").strip(),
                    }
                ),
                None,
            )
            if selected is None:
                raise OSError(
                    f"Serial KISS device {self.hardware_id!r} is not present; "
                    f"configured port {self.port} is unavailable."
                )
        elif selected is None:
            raise OSError(f"Serial KISS port {self.port} is unavailable.")
        with self._lock:
            self._hardware_description = " · ".join(
                value for value in (selected.description, selected.manufacturer, selected.product)
                if value
            ) or None
        return selected.device

    def _connection_status(self) -> dict[str, Any]:
        return {
            "port": self._active_port,
            "configured_port": self.port,
            "baudrate": self.baudrate,
            "hardware_id": self.hardware_id,
            "hardware_description": self._hardware_description,
            "endpoint": self._active_port,
        }


def list_serial_ports() -> list[dict[str, Any]]:
    try:
        from serial.tools import list_ports
    except ImportError as exc:
        raise RuntimeError("Serial port discovery requires pyserial.") from exc
    return [
        {
            "port": entry.device,
            "description": str(entry.description or ""),
            "hardware_id": str(entry.hwid or entry.serial_number or ""),
            "manufacturer": str(entry.manufacturer or ""),
            "product": str(entry.product or ""),
            "serial_number": str(entry.serial_number or ""),
            "vid": entry.vid,
            "pid": entry.pid,
        }
        for entry in list_ports.comports()
    ]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
