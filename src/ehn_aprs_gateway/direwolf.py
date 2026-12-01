from __future__ import annotations

from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import subprocess
from threading import RLock
import tempfile
from typing import Any, Callable

from ehn_aprs_gateway.config import GatewayConfig, direwolf_logdir_problem, render_direwolf_config


_LOG = logging.getLogger("ehn_aprs_gateway.direwolf")


class DireWolfController:
    """Controls only Dire Wolf child processes started by this gateway service."""

    def __init__(
        self,
        *,
        config_path: Path,
        log_path: Path,
        packet_log_dir: Path | None = None,
        popen_factory: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
    ) -> None:
        self.config_path = config_path
        self.log_path = log_path
        self.packet_log_dir = packet_log_dir
        self._popen_factory = popen_factory
        self._process: subprocess.Popen[bytes] | None = None
        self._process_config_fingerprint: str | None = None
        self._process_packet_log_dir: Path | None = None
        self._last_exit_code: int | None = None
        self._lock = RLock()

    def start(self, config: GatewayConfig) -> dict[str, Any]:
        if not config.direwolf_executable:
            raise ValueError("Set the Dire Wolf executable path before starting the modem.")
        if config.station_address is None:
            raise ValueError("Set the APRS station callsign before starting Dire Wolf.")
        executable = Path(config.direwolf_executable).expanduser()
        try:
            executable = executable.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"Dire Wolf executable was not found: {executable}") from exc
        if not executable.is_file():
            raise ValueError("Dire Wolf executable path must name a file.")

        with self._lock:
            current = self._current_process()
            if current is not None:
                raise RuntimeError(f"Dire Wolf is already running under this gateway (PID {current.pid}).")
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            packet_log_dir = self.usable_packet_log_dir()
            if packet_log_dir is not None:
                packet_log_dir.mkdir(parents=True, exist_ok=True)
            config_text = render_direwolf_config(config, packet_log_dir=packet_log_dir)
            _atomic_write_text(self.config_path, config_text)
            fingerprint = _config_fingerprint(config)
            log_file = self.log_path.open("ab")
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                process = self._popen_factory(
                    [str(executable), "-c", str(self.config_path)],
                    cwd=str(executable.parent),
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    close_fds=True,
                    creationflags=creation_flags,
                )
            except OSError as exc:
                log_file.close()
                raise RuntimeError(f"Could not start Dire Wolf: {exc}") from exc
            log_file.close()
            self._process = process
            self._process_config_fingerprint = fingerprint
            self._process_packet_log_dir = packet_log_dir
            self._last_exit_code = None
            return self.get_status(config)

    def usable_packet_log_dir(self) -> Path | None:
        if self.packet_log_dir is None or direwolf_logdir_problem(self.packet_log_dir) is not None:
            return None
        return self.packet_log_dir

    def stop(self) -> dict[str, Any]:
        with self._lock:
            process = self._current_process()
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5.0)
                self._last_exit_code = process.returncode
            self._process = None
            self._process_config_fingerprint = None
            return self._status_unlocked(None)

    def get_status(self, config: GatewayConfig) -> dict[str, Any]:
        with self._lock:
            self._current_process()
            return self._status_unlocked(config)

    def _current_process(self) -> subprocess.Popen[bytes] | None:
        process = self._process
        if process is not None and process.poll() is not None:
            _LOG.warning("Managed Dire Wolf process exited with status %s.", process.returncode)
            self._last_exit_code = process.returncode
            self._process = None
            self._process_config_fingerprint = None
            return None
        return process

    def _status_unlocked(self, config: GatewayConfig | None) -> dict[str, Any]:
        process = self._process
        if process is not None and process.poll() is not None:
            self._last_exit_code = process.returncode
            self._process = None
            self._process_config_fingerprint = None
            process = None
        return {
            "status": "running" if process is not None else "stopped",
            "managed_by_gateway": True,
            "pid": process.pid if process is not None else None,
            "executable": config.direwolf_executable if config is not None else None,
            "config_file": str(self.config_path) if self.config_path.exists() else None,
            "log_file": str(self.log_path),
            "packet_log_dir": str(self.packet_log_dir) if self.packet_log_dir is not None else None,
            "packet_log_active": process is not None and self._process_packet_log_dir is not None,
            "exit_code": process.returncode if process is not None else self._last_exit_code,
            "configuration_applied": (
                process is not None
                and config is not None
                and self._process_config_fingerprint == _config_fingerprint(config)
            ),
        }


def _config_fingerprint(config: GatewayConfig) -> str:
    # These switches are enforced by the gateway and do not change Dire Wolf's configuration.
    values = {
        key: value for key, value in config.as_dict().items()
        if key not in {"message_tx_enabled", "auto_ack_enabled"}
    }
    serialized = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(serialized.encode("utf-8")).hexdigest()


def _atomic_write_text(path: Path, content: str) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
