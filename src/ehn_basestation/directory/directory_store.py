from __future__ import annotations

from collections.abc import Callable
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import uuid

from ehn_aprs_gateway.protocol import normalize_aprs_address
from ehn_basestation.directory.aprs_settings import APRSSettingsConflictError, validate_aprs_settings


class AmbiguousEndpointError(LookupError):
    pass


class RegistrationConflictError(ValueError):
    pass


class APRSRegistrationConflictError(RegistrationConflictError):
    pass


class DirectoryVerificationError(ValueError):
    pass


def has_assigned_ehn_identity(label: str, user_id: str, retention_class: str) -> bool:
    label = label.strip()
    user_id = user_id.strip()
    return bool(label) and not (
        label == user_id
        and (retention_class.strip().upper() == "FIELD_OBSERVED" or re.fullmatch(r"user-[0-9a-f]{12}", user_id))
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_record_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _normalize_bool(value: bool) -> int:
    return 1 if value else 0


def _registration_address(network: str, address: str) -> tuple[str, str]:
    network = str(network or "").strip().upper()
    address = str(address or "").strip()
    if not network or not address:
        raise ValueError("Registration requires a network and address.")
    if network == "APRS":
        address = normalize_aprs_address(address)
    return network, address


def _registration_address_matches(network: str, first: str, second: str) -> bool:
    if network == "APRS":
        return normalize_aprs_address(first) == normalize_aprs_address(second)
    return first.strip() == second


@dataclass(frozen=True, slots=True)
class UserRecord:
    user_id: str
    display_name: str
    status: str
    home_region: str
    is_local_to_station: bool
    retention_class: str
    promotion_status: str
    created_at: str
    updated_at: str

    def as_dict(self) -> dict[str, str]:
        return {
            "user_id": self.user_id,
            "display_name": self.display_name,
            "status": self.status,
            "home_region": self.home_region,
            "is_local_to_station": str(self.is_local_to_station),
            "retention_class": self.retention_class,
            "promotion_status": self.promotion_status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class IdentityRecord:
    identity_id: str
    user_id: str
    identity_type: str
    display_name: str
    messaging_mode: str
    policy_id: str | None
    status: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class EndpointRecord:
    endpoint_id: str
    identity_id: str
    network: str
    native_address: str
    verified: bool
    enabled: bool
    priority: int
    trust_level: str
    replication_class: str
    last_verified_at: str | None
    capability_tags: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class LocalUserEntry:
    user: UserRecord
    identity: IdentityRecord
    endpoints: tuple[EndpointRecord, ...]
    profile: dict[str, object] | None = None
    source_station: str | None = None
    conflict_flag: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "user": self.user.as_dict(),
            "identity": {
                "identity_id": self.identity.identity_id,
                "user_id": self.identity.user_id,
                "identity_type": self.identity.identity_type,
                "display_name": self.identity.display_name,
                "messaging_mode": self.identity.messaging_mode,
                "policy_id": str(self.identity.policy_id),
                "status": self.identity.status,
                "created_at": self.identity.created_at,
                "updated_at": self.identity.updated_at,
            },
            "endpoints": [
                {
                    "endpoint_id": endpoint.endpoint_id,
                    "identity_id": endpoint.identity_id,
                    "network": endpoint.network,
                    "native_address": endpoint.native_address,
                    "verified": str(endpoint.verified),
                    "enabled": str(endpoint.enabled),
                    "priority": endpoint.priority,
                    "trust_level": endpoint.trust_level,
                    "replication_class": endpoint.replication_class,
                    "last_verified_at": str(endpoint.last_verified_at),
                    "capability_tags": endpoint.capability_tags,
                    "updated_at": endpoint.updated_at,
                }
                for endpoint in self.endpoints
            ],
            "profile": dict(self.profile or {}),
            "source_station": self.source_station,
            "conflict_flag": str(self.conflict_flag),
        }


class DirectoryStore:
    def __init__(self, database_path: Path, *, origin_station_id: str) -> None:
        self._database_path = Path(database_path).resolve()
        self._origin_station_id = str(origin_station_id).strip()

    def initialize(self) -> None:
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    home_region TEXT NOT NULL,
                    is_local_to_station INTEGER NOT NULL,
                    retention_class TEXT NOT NULL,
                    promotion_status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS identities (
                    identity_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    identity_type TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    messaging_mode TEXT NOT NULL,
                    policy_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(user_id)
                );

                CREATE TABLE IF NOT EXISTS endpoints (
                    endpoint_id TEXT PRIMARY KEY,
                    identity_id TEXT NOT NULL,
                    network TEXT NOT NULL,
                    native_address TEXT NOT NULL,
                    verified INTEGER NOT NULL,
                    enabled INTEGER NOT NULL,
                    priority INTEGER NOT NULL,
                    trust_level TEXT NOT NULL,
                    replication_class TEXT NOT NULL,
                    last_verified_at TEXT,
                    capability_tags TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(identity_id) REFERENCES identities(identity_id)
                );

                CREATE TABLE IF NOT EXISTS replication_state (
                    record_type TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    origin_station_id TEXT NOT NULL,
                    origin_version INTEGER NOT NULL,
                    last_modified_at TEXT NOT NULL,
                    sync_priority INTEGER NOT NULL,
                    replication_class TEXT NOT NULL,
                    conflict_flag INTEGER NOT NULL,
                    promotion_state TEXT NOT NULL,
                    PRIMARY KEY (record_type, record_id)
                );

                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id TEXT PRIMARY KEY,
                    given_name TEXT NOT NULL,
                    family_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone_primary TEXT NOT NULL,
                    preferred_language TEXT NOT NULL DEFAULT 'en',
                    home_location_text TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    member_status TEXT NOT NULL,
                    operator_notes TEXT NOT NULL,
                    teams_csv TEXT NOT NULL,
                    roles_csv TEXT NOT NULL,
                    active_group_member INTEGER NOT NULL,
                    last_active_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES users(user_id)
                );

                CREATE TABLE IF NOT EXISTS identity_profiles (
                    identity_id TEXT PRIMARY KEY,
                    routing_notes TEXT NOT NULL,
                    rcs_name TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(identity_id) REFERENCES identities(identity_id)
                );

                CREATE TABLE IF NOT EXISTS endpoint_metadata (
                    endpoint_meta_id TEXT PRIMARY KEY,
                    endpoint_id TEXT NOT NULL,
                    meta_key TEXT NOT NULL,
                    meta_value TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(endpoint_id) REFERENCES endpoints(endpoint_id)
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    event_id TEXT PRIMARY KEY,
                    event_ts TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    subject_type TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    source_station_id TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS aprs_user_settings (
                    user_id TEXT PRIMARY KEY,
                    settings_json TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(user_id)
                );
                CREATE TABLE IF NOT EXISTS aprs_registrations (
                    address TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    user_id TEXT,
                    notice_state TEXT NOT NULL,
                    notice_detail TEXT,
                    notice_kind TEXT NOT NULL DEFAULT 'initial',
                    last_request_id TEXT NOT NULL DEFAULT ''
                );
                """
            )
            self._ensure_schema_columns(connection)
            connection.commit()
            self._migrate_registration_requests(connection)

    def _migrate_registration_requests(self, connection: sqlite3.Connection) -> None:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS registration_requests (
                    network TEXT NOT NULL,
                    address TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    user_id TEXT,
                    notice_state TEXT NOT NULL,
                    notice_detail TEXT,
                    notice_kind TEXT NOT NULL DEFAULT 'initial',
                    last_request_id TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (network, address)
                )
                """
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS directory_migrations (name TEXT PRIMARY KEY)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS registration_receipts (
                    network TEXT NOT NULL,
                    receipt_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    user_id TEXT,
                    endpoint_id TEXT,
                    PRIMARY KEY (network, receipt_id)
                )
                """
            )
            migrated = connection.execute(
                "SELECT 1 FROM directory_migrations WHERE name = ?",
                ("registration_requests_v1",),
            ).fetchone()
            if migrated is None:
                connection.execute(
                    """
                    INSERT INTO registration_requests
                        (network, address, status, requested_at, updated_at, user_id,
                         notice_state, notice_detail, notice_kind, last_request_id)
                    SELECT 'APRS', address, status, requested_at, updated_at, user_id,
                           notice_state, notice_detail, notice_kind, last_request_id
                    FROM aprs_registrations
                    """
                )
                connection.execute(
                    "INSERT INTO directory_migrations (name) VALUES (?)",
                    ("registration_requests_v1",),
                )

    def _ensure_schema_columns(self, connection: sqlite3.Connection) -> None:
        registration_columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(aprs_registrations)").fetchall()
        }
        if "notice_kind" not in registration_columns:
            connection.execute(
                "ALTER TABLE aprs_registrations ADD COLUMN notice_kind TEXT NOT NULL DEFAULT 'initial'"
            )
        if "last_request_id" not in registration_columns:
            connection.execute(
                "ALTER TABLE aprs_registrations ADD COLUMN last_request_id TEXT NOT NULL DEFAULT ''"
            )
        user_profile_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(user_profiles)").fetchall()
        }
        if "preferred_language" not in user_profile_columns:
            connection.execute(
                "ALTER TABLE user_profiles ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'en'"
            )

        identity_profile_columns = {
            str(row[1])
            for row in connection.execute("PRAGMA table_info(identity_profiles)").fetchall()
        }
        if "rcs_name" not in identity_profile_columns:
            connection.execute(
                "ALTER TABLE identity_profiles ADD COLUMN rcs_name TEXT NOT NULL DEFAULT ''"
            )

    def list_audit_events(self, *, limit: int = 100) -> list[dict[str, object]]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT event_id, event_ts, actor, action, subject_type, subject_id,
                       summary, source_station_id, details_json
                FROM audit_log
                ORDER BY event_ts DESC, event_id DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        events: list[dict[str, object]] = []
        for row in rows:
            raw_details = str(row[8] or "{}")
            try:
                details = json.loads(raw_details)
            except json.JSONDecodeError:
                details = {"raw": raw_details}
            events.append(
                {
                    "event_id": str(row[0]),
                    "event_ts": str(row[1]),
                    "actor": str(row[2]),
                    "action": str(row[3]),
                    "subject_type": str(row[4]),
                    "subject_id": str(row[5]),
                    "summary": str(row[6]),
                    "source_station_id": str(row[7]),
                    "details": details,
                }
            )
        return events

    def list_users(
        self,
        *,
        local_only: bool | None = None,
        promotion_status: str | None = None,
        retention_class: str | None = None,
        exclude_retention_classes: tuple[str, ...] = (),
    ) -> list[LocalUserEntry]:
        with closing(self._connect()) as connection:
            query = """
                SELECT
                    u.user_id,
                    u.display_name,
                    u.status,
                    u.home_region,
                    u.is_local_to_station,
                    u.retention_class,
                    u.promotion_status,
                    u.created_at,
                    u.updated_at,
                    i.identity_id,
                    i.identity_type,
                    i.display_name,
                    i.messaging_mode,
                    i.policy_id,
                    i.status,
                    i.created_at,
                    i.updated_at,
                    COALESCE(rs.origin_station_id, ?),
                    COALESCE(rs.conflict_flag, 0)
                FROM users u
                JOIN identities i ON i.identity_id = (
                    SELECT i2.identity_id
                    FROM identities i2
                    WHERE i2.user_id = u.user_id
                    ORDER BY i2.updated_at DESC, i2.identity_id DESC
                    LIMIT 1
                )
                LEFT JOIN replication_state rs ON rs.record_type = 'user' AND rs.record_id = u.user_id
                WHERE 1 = 1
            """
            params: list[object] = [self._origin_station_id]
            if local_only is not None:
                query += " AND u.is_local_to_station = ?"
                params.append(_normalize_bool(local_only))
            if promotion_status:
                query += " AND u.promotion_status = ?"
                params.append(str(promotion_status).strip())
            if retention_class:
                query += " AND u.retention_class = ?"
                params.append(str(retention_class).strip())
            for excluded_retention_class in exclude_retention_classes:
                query += " AND u.retention_class != ?"
                params.append(str(excluded_retention_class).strip())
            query += " ORDER BY u.display_name, u.user_id"
            rows = connection.execute(query, tuple(params)).fetchall()

            result = [self._entry_from_join_row(connection, row) for row in rows]
        return result

    def get_user_by_id(self, user_id: str) -> LocalUserEntry | None:
        normalized_user_id = str(user_id or "").strip()
        if not normalized_user_id:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT
                    u.user_id,
                    u.display_name,
                    u.status,
                    u.home_region,
                    u.is_local_to_station,
                    u.retention_class,
                    u.promotion_status,
                    u.created_at,
                    u.updated_at,
                    i.identity_id,
                    i.identity_type,
                    i.display_name,
                    i.messaging_mode,
                    i.policy_id,
                    i.status,
                    i.created_at,
                    i.updated_at,
                    COALESCE(rs.origin_station_id, ?),
                    COALESCE(rs.conflict_flag, 0)
                FROM users u
                JOIN identities i ON i.user_id = u.user_id
                LEFT JOIN replication_state rs ON rs.record_type = 'user' AND rs.record_id = u.user_id
                WHERE u.user_id = ?
                ORDER BY i.updated_at DESC
                LIMIT 1
                """,
                (self._origin_station_id, normalized_user_id),
            ).fetchone()
            if row is None:
                return None
            return self._entry_from_join_row(connection, row)

    def find_user_by_endpoint(
        self, *, network: str, native_address: str, require_unique: bool = False,
        _connection: sqlite3.Connection | None = None,
    ) -> LocalUserEntry | None:
        normalized_network = str(network or "").strip().upper()
        normalized_address = str(native_address or "").strip()
        if not normalized_network or not normalized_address:
            return None
        if normalized_network == "APRS":
            normalized_address = normalize_aprs_address(normalized_address)
        address_predicate = (
            "UPPER(e.native_address) IN (?, ?)" if normalized_network == "APRS"
            else "e.native_address = ?"
        )
        addresses = (
            (normalized_address, normalized_address + "-0" if "-" not in normalized_address else normalized_address)
            if normalized_network == "APRS" else (normalized_address,)
        )
        with (closing(self._connect()) if _connection is None else nullcontext(_connection)) as connection:
            rows = connection.execute(
                f"""
                SELECT DISTINCT
                    u.user_id,
                    u.display_name,
                    u.status,
                    u.home_region,
                    u.is_local_to_station,
                    u.retention_class,
                    u.promotion_status,
                    u.created_at,
                    u.updated_at,
                    i.identity_id,
                    i.identity_type,
                    i.display_name,
                    i.messaging_mode,
                    i.policy_id,
                    i.status,
                    i.created_at,
                    i.updated_at,
                    COALESCE(rs.origin_station_id, ?),
                    COALESCE(rs.conflict_flag, 0)
                FROM endpoints e
                JOIN identities i ON i.identity_id = e.identity_id
                JOIN users u ON u.user_id = i.user_id
                LEFT JOIN replication_state rs ON rs.record_type = 'user' AND rs.record_id = u.user_id
                WHERE e.network = ? AND {address_predicate}
                ORDER BY e.priority DESC, i.updated_at DESC
                LIMIT 2
                """,
                (self._origin_station_id, normalized_network, *addresses),
            ).fetchall()
            if not rows:
                return None
            if (normalized_network == "APRS" or require_unique) and len(rows) > 1:
                raise AmbiguousEndpointError(
                    f"{normalized_network} endpoint {normalized_address} matches multiple identities."
                )
            return self._entry_from_join_row(connection, rows[0])

    def find_user_by_rcs_name(self, rcs_name: str) -> LocalUserEntry | None:
        normalized_name = str(rcs_name or "").strip()
        if not normalized_name:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT
                    u.user_id,
                    u.display_name,
                    u.status,
                    u.home_region,
                    u.is_local_to_station,
                    u.retention_class,
                    u.promotion_status,
                    u.created_at,
                    u.updated_at,
                    i.identity_id,
                    i.identity_type,
                    i.display_name,
                    i.messaging_mode,
                    i.policy_id,
                    i.status,
                    i.created_at,
                    i.updated_at,
                    COALESCE(rs.origin_station_id, ?),
                    COALESCE(rs.conflict_flag, 0)
                FROM identity_profiles ip
                JOIN identities i ON i.identity_id = ip.identity_id
                JOIN users u ON u.user_id = i.user_id
                LEFT JOIN replication_state rs ON rs.record_type = 'user' AND rs.record_id = u.user_id
                WHERE ip.rcs_name = ?
                ORDER BY i.updated_at DESC
                LIMIT 1
                """,
                (self._origin_station_id, normalized_name),
            ).fetchone()
            if row is None:
                return None
            return self._entry_from_join_row(connection, row)

    def find_user_by_identity_display_name(self, identity_display_name: str) -> LocalUserEntry | None:
        normalized_name = str(identity_display_name or "").strip()
        if not normalized_name:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT
                    u.user_id,
                    u.display_name,
                    u.status,
                    u.home_region,
                    u.is_local_to_station,
                    u.retention_class,
                    u.promotion_status,
                    u.created_at,
                    u.updated_at,
                    i.identity_id,
                    i.identity_type,
                    i.display_name,
                    i.messaging_mode,
                    i.policy_id,
                    i.status,
                    i.created_at,
                    i.updated_at,
                    COALESCE(rs.origin_station_id, ?),
                    COALESCE(rs.conflict_flag, 0)
                FROM identities i
                JOIN users u ON u.user_id = i.user_id
                LEFT JOIN replication_state rs ON rs.record_type = 'user' AND rs.record_id = u.user_id
                WHERE i.display_name = ? COLLATE NOCASE
                ORDER BY i.updated_at DESC
                LIMIT 1
                """,
                (self._origin_station_id, normalized_name),
            ).fetchone()
            if row is None:
                return None
            return self._entry_from_join_row(connection, row)

    def save_directory_user(
        self,
        payload: dict[str, object],
        *,
        audit_actor: str = "system",
        audit_action: str = "save_directory_user",
    ) -> LocalUserEntry:
        now = _utc_now_iso()
        incoming_user = payload.get("user") if isinstance(payload.get("user"), dict) else {}
        incoming_identity = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
        incoming_profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
        incoming_endpoints = payload.get("endpoints") if isinstance(payload.get("endpoints"), list) else []

        user_id = str(incoming_user.get("user_id") or "").strip() or _new_record_id("user")
        requested_identity_id = str(incoming_identity.get("identity_id") or "").strip()
        display_name = str(incoming_user.get("display_name") or "").strip() or "Unnamed user"
        status = str(incoming_user.get("status") or incoming_profile.get("general_status") or "active").strip() or "active"
        home_region = str(incoming_user.get("home_region") or incoming_profile.get("home_region") or "").strip()
        is_local_to_station = bool(incoming_user.get("is_local_to_station") in {True, "True", "true", 1, "1"})
        retention_class = str(incoming_user.get("retention_class") or incoming_profile.get("retention_class") or "TRUSTED_STATION").strip() or "TRUSTED_STATION"
        promotion_status = str(incoming_user.get("promotion_status") or incoming_profile.get("promotion_status") or "LOCAL_ONLY").strip() or "LOCAL_ONLY"
        requested_identity = str(incoming_identity.get("display_name") or incoming_profile.get("primary_identity_label") or "").strip()
        identity_display_name = requested_identity or display_name
        identity_type = str(incoming_identity.get("identity_type") or incoming_profile.get("identity_type") or "USER").strip() or "USER"
        messaging_mode = str(incoming_identity.get("messaging_mode") or incoming_profile.get("messaging_mode") or "BOTH").strip() or "BOTH"
        policy_id = str(incoming_identity.get("policy_id") or incoming_profile.get("policy_profile") or "").strip() or None
        if any(
            isinstance(endpoint, dict)
            and str(endpoint.get("network") or "").strip()
            and str(endpoint.get("native_address") or "").strip()
            and endpoint.get("verified") in {True, "True", "true", 1, "1", "Yes", "yes"}
            for endpoint in incoming_endpoints
        ) and not has_assigned_ehn_identity(requested_identity, user_id, retention_class):
            raise DirectoryVerificationError("Assign an EHN Identity before verifying an endpoint.")

        with closing(self._connect()) as connection:
            existing = connection.execute(
                "SELECT created_at FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            created_at = str(existing[0]) if existing else now
            identity_id = requested_identity_id or self._find_latest_identity_id(connection, user_id) or _new_record_id("identity")

            connection.execute(
                """
                INSERT INTO users (
                    user_id, display_name, status, home_region, is_local_to_station,
                    retention_class, promotion_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    status = excluded.status,
                    home_region = excluded.home_region,
                    is_local_to_station = excluded.is_local_to_station,
                    retention_class = excluded.retention_class,
                    promotion_status = excluded.promotion_status,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    display_name,
                    status,
                    home_region,
                    _normalize_bool(is_local_to_station),
                    retention_class,
                    promotion_status,
                    created_at,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO identities (
                    identity_id, user_id, identity_type, display_name, messaging_mode,
                    policy_id, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(identity_id) DO UPDATE SET
                    user_id = excluded.user_id,
                    identity_type = excluded.identity_type,
                    display_name = excluded.display_name,
                    messaging_mode = excluded.messaging_mode,
                    policy_id = excluded.policy_id,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    identity_id,
                    user_id,
                    identity_type,
                    identity_display_name,
                    messaging_mode,
                    policy_id,
                    status,
                    created_at,
                    now,
                ),
            )
            self._save_profile_tables(connection, user_id=user_id, identity_id=identity_id, profile=incoming_profile, updated_at=now)
            self._replace_endpoints(connection, identity_id=identity_id, endpoints=incoming_endpoints, updated_at=now)
            self._upsert_replication_state(
                connection,
                record_type="user",
                record_id=user_id,
                last_modified_at=now,
                replication_class=retention_class,
                promotion_state=promotion_status,
            )
            self._upsert_replication_state(
                connection,
                record_type="identity",
                record_id=identity_id,
                last_modified_at=now,
                replication_class=retention_class,
                promotion_state=promotion_status,
            )
            self._record_audit_event(
                connection,
                actor=audit_actor,
                action=audit_action,
                subject_type="user",
                subject_id=user_id,
                summary=f"Saved directory user {display_name}.",
                details={
                    "identity_id": identity_id,
                    "promotion_status": promotion_status,
                    "retention_class": retention_class,
                    "endpoint_count": len(incoming_endpoints),
                    "is_local_to_station": is_local_to_station,
                },
            )
            connection.commit()

        reloaded = self.get_user_by_id(user_id)
        if reloaded is not None:
            return reloaded
        raise LookupError(f"Saved directory user {user_id} could not be reloaded.")

    def save_aprs_settings(self, user_id: str, payload: object, *, audit_actor: str = "system") -> LocalUserEntry:
        if not isinstance(payload, dict):
            raise ValueError("APRS settings must be an object.")
        revision = payload.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise ValueError("APRS settings revision must be a nonnegative integer.")
        now = _utc_now_iso()
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            user = connection.execute(
                "SELECT retention_class, promotion_status FROM users WHERE user_id = ?", (user_id,),
            ).fetchone()
            if user is None:
                raise LookupError("EHN directory user was not found.")
            if not connection.execute(
                "SELECT 1 FROM endpoints e JOIN identities i ON i.identity_id = e.identity_id "
                "WHERE i.user_id = ? AND UPPER(e.network) = 'APRS'", (user_id,),
            ).fetchone():
                raise ValueError("An APRS endpoint is required before saving APRS user settings.")
            existing = connection.execute(
                "SELECT revision FROM aprs_user_settings WHERE user_id = ?", (user_id,),
            ).fetchone()
            if revision != (existing[0] if existing else 0):
                raise APRSSettingsConflictError("APRS settings changed elsewhere. Reload before saving.")
            user_ids = {str(row[0]) for row in connection.execute("SELECT user_id FROM users")}
            settings = validate_aprs_settings(payload, user_ids)
            connection.execute(
                "INSERT INTO aprs_user_settings VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET settings_json=excluded.settings_json, "
                "revision=excluded.revision, updated_at=excluded.updated_at",
                (user_id, json.dumps(settings), revision + 1, now),
            )
            connection.execute("UPDATE users SET updated_at = ? WHERE user_id = ?", (now, user_id))
            self._upsert_replication_state(
                connection, record_type="user", record_id=user_id, last_modified_at=now,
                replication_class=str(user[0]), promotion_state=str(user[1]),
            )
            self._record_audit_event(
                connection, actor=audit_actor, action="save_aprs_settings", subject_type="user",
                subject_id=user_id, summary="Saved inactive APRS user rules.",
                details={"revision": revision + 1, "message_rules": len(settings["messages"]),
                         "position_rules": len(settings["positions"]), "execution_enabled": False},
            )
            connection.commit()
        entry = self.get_user_by_id(user_id)
        if entry is None:
            raise LookupError("Saved APRS settings could not be reloaded.")
        return entry

    def _create_pending_registration_user(
        self, connection: sqlite3.Connection, network: str, address: str, display_name: str,
    ) -> str:
        addresses = (address, address + "-0" if "-" not in address else address) if network == "APRS" else (address, address)
        predicate = "UPPER(native_address) IN (?, ?)" if network == "APRS" else "native_address IN (?, ?)"
        if connection.execute(
            f"SELECT 1 FROM endpoints WHERE UPPER(network) = ? AND {predicate} LIMIT 1",
            (network, *addresses),
        ).fetchone():
            raise RegistrationConflictError(f"{network} address already has a Directory endpoint.")
        return self.create_local_user(
            display_name=display_name, endpoint_network=network, endpoint_address=address,
            retention_class="FIELD_OBSERVED", endpoint_trust_level="draft",
            status="pending", endpoint_enabled=False, replication_class="FIELD_OBSERVED",
            audit_actor="router", _connection=connection,
        ).user.user_id

    def migrate_pending_aprs_registrations(self) -> list[str]:
        conflicts: list[str] = []
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT r.address FROM registration_requests r LEFT JOIN users u ON u.user_id = r.user_id "
                "WHERE r.network = 'APRS' AND r.status = 'pending' AND u.user_id IS NULL"
            ).fetchall()
            for (address,) in rows:
                normalized = normalize_aprs_address(address)
                alternatives = (normalized, normalized + "-0" if "-" not in normalized else normalized)
                exists = connection.execute(
                    "SELECT 1 FROM endpoints WHERE UPPER(network) = 'APRS' "
                    "AND UPPER(native_address) IN (?, ?) LIMIT 1", alternatives,
                ).fetchone()
                if exists is None:
                    user_id = self._create_pending_registration_user(
                        connection, "APRS", normalized, normalized.split("-", 1)[0],
                    )
                    connection.execute(
                        "UPDATE registration_requests SET user_id = ? WHERE network = 'APRS' AND address = ?", (user_id, address),
                    )
                else:
                    conflicts.append(address)
        return conflicts

    def is_pending_aprs_user(self, address: str, user_id: str) -> bool:
        return self.is_pending_registration_user("APRS", address, user_id)

    def is_pending_registration_user(
        self, network: str, address: str, user_id: str, *, _connection: sqlite3.Connection | None = None,
    ) -> bool:
        network, address = _registration_address(network, address)
        with (closing(self._connect()) if _connection is None else nullcontext(_connection)) as connection:
            return connection.execute(
                "SELECT 1 FROM registration_requests WHERE network = ? AND address = ? AND user_id = ? "
                "AND status IN ('pending', 'rejected')", (network, address, user_id),
            ).fetchone() is not None

    def request_aprs_registration(
        self, address: str, *, received_at: datetime, new_message: bool = False, request_id: str = "",
    ) -> None:
        address = normalize_aprs_address(address)
        try:
            self.request_registration(
                "APRS", address, display_name=address.split("-", 1)[0], received_at=received_at,
                new_message=new_message, request_id=request_id,
            )
        except RegistrationConflictError as exc:
            raise APRSRegistrationConflictError(str(exc)) from exc

    def request_registration(
        self, network: str, address: str, *, display_name: str, received_at: datetime,
        new_message: bool = False, request_id: str = "",
        _connection: sqlite3.Connection | None = None,
    ) -> None:
        network, address = _registration_address(network, address)
        display_name = str(display_name or "").strip()
        if not display_name:
            raise ValueError("Registration requires a display name.")
        now = _utc_now_iso()
        with (closing(self._connect()) if _connection is None else nullcontext(_connection)) as connection, (
            connection if _connection is None else nullcontext()
        ):
            connection.row_factory = sqlite3.Row
            if _connection is None:
                connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM registration_requests WHERE network = ? AND address = ?", (network, address),
            ).fetchone()
            if existing is not None and (not new_message or (request_id and request_id == existing["last_request_id"])):
                return
            if existing is not None and existing["status"] == "pending":
                if connection.execute("SELECT 1 FROM users WHERE user_id = ?", (existing["user_id"],)).fetchone() is None:
                    user_id = self._create_pending_registration_user(connection, network, address, display_name)
                    connection.execute(
                        "UPDATE registration_requests SET user_id = ? WHERE network = ? AND address = ?",
                        (user_id, network, address),
                    )
                if existing["notice_state"] not in {"queued", "sending"}:
                    connection.execute(
                        "UPDATE registration_requests SET notice_state = 'queued', notice_detail = NULL, "
                        "notice_kind = 'repeat', updated_at = ? WHERE network = ? AND address = ?", (now, network, address),
                    )
                connection.execute(
                    "UPDATE registration_requests SET last_request_id = ? WHERE network = ? AND address = ?",
                    (request_id, network, address),
                )
                return
            if connection.execute(
                "SELECT COUNT(*) FROM registration_requests WHERE network = ? AND status = 'pending'", (network,),
            ).fetchone()[0] >= 100:
                raise RegistrationConflictError(f"{network} registration queue is full.")
            user_id = existing["user_id"] if existing is not None and existing["status"] == "rejected" else None
            user = connection.execute("SELECT status FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if user is not None and user["status"] == "rejected":
                identities = connection.execute("SELECT identity_id, status FROM identities WHERE user_id = ?", (user_id,)).fetchall()
                endpoints = connection.execute(
                    "SELECT e.network, e.native_address, e.enabled FROM endpoints e "
                    "JOIN identities i ON i.identity_id = e.identity_id WHERE i.user_id = ?", (user_id,),
                ).fetchall()
                if (
                    len(identities) != 1 or identities[0]["status"] != "rejected" or len(endpoints) != 1
                    or endpoints[0]["network"].upper() != network
                    or not _registration_address_matches(network, endpoints[0]["native_address"], address)
                    or endpoints[0]["enabled"]
                ):
                    raise RegistrationConflictError("Rejected Directory user has changed; review it in the Directory.")
                connection.execute("UPDATE users SET status = 'pending', updated_at = ? WHERE user_id = ?", (now, user_id))
                connection.execute("UPDATE identities SET status = 'pending', updated_at = ? WHERE identity_id = ?", (now, identities[0]["identity_id"]))
            else:
                user_id = self._create_pending_registration_user(connection, network, address, display_name)
            connection.execute(
                """
                INSERT INTO registration_requests
                    (network, address, status, requested_at, updated_at, user_id, notice_state, last_request_id)
                VALUES (?, ?, 'pending', ?, ?, ?, 'queued', ?)
                ON CONFLICT(network, address) DO UPDATE SET status = 'pending', requested_at = excluded.requested_at,
                    updated_at = excluded.updated_at, user_id = excluded.user_id, notice_state = 'queued',
                    notice_detail = NULL, notice_kind = 'initial', last_request_id = excluded.last_request_id
                """, (network, address, received_at.astimezone(timezone.utc).isoformat(), now, user_id, request_id),
            )
            if existing is not None:
                self._record_audit_event(
                    connection, actor="system", action=f"{network.lower()}_registration_reopened",
                    subject_type=f"{network.lower()}_registration", subject_id=address,
                    summary=f"{network} registration requested again.", details={"previous_status": existing["status"]},
                )

    def apply_registration_receipt(
        self, network: str, receipt_id: str,
        apply: Callable[[sqlite3.Connection], tuple[str, str | None, str | None]],
    ) -> tuple[str, str | None, str | None]:
        if not network or not receipt_id:
            raise ValueError("A registration receipt requires a network and receipt ID.")
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                "SELECT outcome, user_id, endpoint_id FROM registration_receipts "
                "WHERE network = ? AND receipt_id = ?", (network, receipt_id),
            ).fetchone()
            if previous is not None:
                return previous[0], previous[1], previous[2]
            outcome, user_id, endpoint_id = apply(connection)
            connection.execute(
                "INSERT INTO registration_receipts VALUES (?, ?, ?, ?, ?)",
                (network, receipt_id, outcome, user_id, endpoint_id),
            )
            return outcome, user_id, endpoint_id

    def forget_registration_receipt(self, network: str, receipt_id: str) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "DELETE FROM registration_receipts WHERE network = ? AND receipt_id = ?", (network, receipt_id),
            )

    def list_aprs_registrations(self) -> list[dict[str, object]]:
        return [
            {key: value for key, value in row.items() if key != "network"}
            for row in self.list_registration_requests(network="APRS")
        ]

    def list_registration_requests(self, *, network: str | None = None) -> list[dict[str, object]]:
        normalized_network = str(network or "").strip().upper()
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT network, address, status, requested_at, updated_at, user_id, notice_state,
                       notice_detail, notice_kind, last_request_id
                FROM registration_requests WHERE (? = '' OR network = ?)
                ORDER BY (status = 'pending') DESC, updated_at DESC LIMIT 200
                """, (normalized_network, normalized_network),
            ).fetchall()
        return [dict(row) for row in rows]

    def decide_aprs_registration(
        self, address: str, action: str, *, link_user_id: str | None = None,
    ) -> None:
        try:
            self.decide_registration("APRS", address, action, link_user_id=link_user_id)
        except RegistrationConflictError as exc:
            raise APRSRegistrationConflictError(str(exc)) from exc

    def decide_registration(
        self, network: str, address: str, action: str, *, link_user_id: str | None = None,
    ) -> None:
        network, address = _registration_address(network, address)
        callsign = address.split("-", 1)[0] if network == "APRS" else ""
        if action not in {"approve", "reject"} or (link_user_id is not None and action != "approve"):
            raise ValueError("Choose approve or reject.")
        if link_user_id is not None and network != "APRS":
            raise ValueError("Merging registrations is not supported for this network.")
        status = "approved" if action == "approve" else "rejected"
        now = _utc_now_iso()
        with closing(self._connect()) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN IMMEDIATE")
            entry = connection.execute(
                "SELECT * FROM registration_requests WHERE network = ? AND address = ?", (network, address)
            ).fetchone()
            if entry is None or entry["status"] != "pending":
                raise RegistrationConflictError("Registration no longer has the required status.")
            if entry["notice_state"] == "sending":
                raise RegistrationConflictError("A registration reply is in progress. Try again shortly.")
            user_id = entry["user_id"]
            identities = connection.execute(
                "SELECT identity_id, status FROM identities WHERE user_id = ?", (user_id,),
            ).fetchall()
            endpoints = connection.execute(
                "SELECT e.* FROM endpoints e JOIN identities i ON i.identity_id = e.identity_id WHERE i.user_id = ?",
                (user_id,),
            ).fetchall()
            candidate = connection.execute(
                "SELECT status, retention_class, promotion_status FROM users WHERE user_id = ?", (user_id,),
            ).fetchone()
            if (
                candidate is None or candidate["status"] != "pending" or len(identities) != 1
                or identities[0]["status"] != "pending" or len(endpoints) != 1
                or endpoints[0]["network"].upper() != network
                or not _registration_address_matches(network, endpoints[0]["native_address"], address)
                or endpoints[0]["enabled"]
            ):
                raise RegistrationConflictError(f"Pending Directory user or {network} endpoint has changed; review it in the Directory.")
            aliases = (address, address + "-0" if "-" not in address else address) if network == "APRS" else (address, address)
            predicate = "UPPER(native_address) IN (?, ?)" if network == "APRS" else "native_address IN (?, ?)"
            matches = connection.execute(
                f"SELECT endpoint_id FROM endpoints WHERE UPPER(network) = ? AND {predicate}", (network, *aliases),
            ).fetchall()
            if len(matches) != 1:
                raise RegistrationConflictError("Multiple Directory endpoints match this exact address.")
            endpoint = endpoints[0]
            if link_user_id is not None:
                target = connection.execute(
                    """
                    SELECT i.identity_id, u.retention_class, u.promotion_status
                    FROM users u JOIN identities i ON i.user_id = u.user_id
                    WHERE u.user_id = ? AND u.user_id != ? AND u.status IN ('active', 'observed')
                      AND i.status IN ('active', 'observed')
                      AND (u.display_name = ? COLLATE NOCASE OR i.display_name = ? COLLATE NOCASE
                           OR u.user_id = ? COLLATE NOCASE)
                      AND NOT EXISTS (
                          SELECT 1 FROM identities other_i JOIN endpoints e ON e.identity_id = other_i.identity_id
                          WHERE other_i.user_id = u.user_id AND UPPER(e.network) = 'APRS'
                      )
                    """, (link_user_id, user_id, callsign, callsign, callsign),
                ).fetchall()
                if len(target) != 1:
                    raise RegistrationConflictError("The selected user must match the callsign and have no APRS endpoint.")
                connection.execute(
                    "UPDATE endpoints SET identity_id = ?, enabled = 1, replication_class = ?, updated_at = ? WHERE endpoint_id = ?",
                    (target[0]["identity_id"], target[0]["retention_class"], now, endpoint["endpoint_id"]),
                )
                self._upsert_replication_state(
                    connection, record_type="endpoint", record_id=endpoint["endpoint_id"], last_modified_at=now,
                    replication_class=target[0]["retention_class"], promotion_state=target[0]["promotion_status"],
                )
                self.delete_directory_user(user_id, audit_actor="operator", audit_action="merge_aprs_pending_user", _connection=connection)
                user_id = link_user_id
            else:
                connection.execute("UPDATE users SET status = ?, updated_at = ? WHERE user_id = ?", ("active" if action == "approve" else "rejected", now, user_id))
                connection.execute("UPDATE identities SET status = ?, updated_at = ? WHERE identity_id = ?", ("active" if action == "approve" else "rejected", now, identities[0]["identity_id"]))
                for record_type, record_id in (("user", user_id), ("identity", identities[0]["identity_id"])):
                    self._upsert_replication_state(
                        connection, record_type=record_type, record_id=record_id, last_modified_at=now,
                        replication_class=candidate["retention_class"], promotion_state=candidate["promotion_status"],
                    )
                if action == "approve":
                    connection.execute("UPDATE endpoints SET enabled = 1, updated_at = ? WHERE endpoint_id = ?", (now, endpoint["endpoint_id"]))
                    self._upsert_replication_state(
                        connection, record_type="endpoint", record_id=endpoint["endpoint_id"], last_modified_at=now,
                        replication_class=endpoint["replication_class"], promotion_state=candidate["promotion_status"],
                    )
            connection.execute(
                """
                UPDATE registration_requests SET status = ?, updated_at = ?, user_id = ?,
                    notice_state = ?, notice_detail = NULL WHERE network = ? AND address = ?
                """, (status, now, user_id, "queued" if action == "approve" else "cancelled", network, address),
            )
            self._record_audit_event(
                connection, actor="operator", action=f"{network.lower()}_registration_{action}",
                subject_type=f"{network.lower()}_registration", subject_id=address,
                summary=f"{network} registration {status}.",
                details={"user_id": user_id, "linked": link_user_id is not None},
            )

    def claim_aprs_registration_notice(self) -> tuple[str, str] | None:
        return self.claim_registration_notice("APRS")

    def claim_registration_notice(self, network: str) -> tuple[str, str] | None:
        network = str(network or "").strip().upper()
        if not network:
            raise ValueError("Registration requires a network.")
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE registration_requests SET notice_state = 'expired' "
                "WHERE network = ? AND notice_state = 'queued' AND updated_at <= ?",
                (network, cutoff),
            )
            row = connection.execute(
                """
                SELECT address,
                    CASE WHEN status = 'pending' AND notice_kind = 'repeat' THEN 'pending_repeat'
                         ELSE status END
                FROM registration_requests WHERE network = ? AND notice_state = 'queued'
                ORDER BY (status = 'approved') DESC, updated_at LIMIT 1
                """, (network,),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE registration_requests SET notice_state = 'sending' WHERE network = ? AND address = ?",
                (network, row[0]),
            )
            return row[0], row[1]

    def aprs_registration_display_name(self, address: str) -> str | None:
        return self.registration_display_name("APRS", address)

    def registration_display_name(self, network: str, address: str) -> str | None:
        network, address = _registration_address(network, address)
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT u.display_name FROM registration_requests r
                JOIN users u ON u.user_id = r.user_id
                WHERE r.network = ? AND r.address = ? AND r.status = 'approved' AND r.notice_state = 'sending'
                """, (network, address),
            ).fetchone()
        return str(row[0]) if row is not None else None

    def finish_aprs_registration_notice(self, address: str, state: str, detail: str | None = None) -> None:
        self.finish_registration_notice("APRS", address, state, detail)

    def finish_registration_notice(self, network: str, address: str, state: str, detail: str | None = None) -> None:
        network, address = _registration_address(network, address)
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "UPDATE registration_requests SET notice_state = ?, notice_detail = ? "
                "WHERE network = ? AND address = ? AND notice_state = 'sending'",
                (state, detail, network, address),
            )

    def recover_aprs_registration_notices(self) -> None:
        self.recover_registration_notices("APRS")

    def recover_registration_notices(self, network: str) -> None:
        network = str(network or "").strip().upper()
        if not network:
            raise ValueError("Registration requires a network.")
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                UPDATE registration_requests SET notice_state = 'uncertain',
                    notice_detail = 'Reply was interrupted; it will not be sent again automatically.'
                WHERE network = ? AND notice_state = 'sending'
                """, (network,),
            )

    def create_local_user(
        self,
        *,
        display_name: str,
        home_region: str = "",
        retention_class: str = "FIELD_OPERATIONAL",
        promotion_status: str = "LOCAL_ONLY",
        identity_display_name: str | None = None,
        identity_type: str = "USER",
        messaging_mode: str = "BOTH",
        endpoint_network: str | None = None,
        endpoint_address: str | None = None,
        endpoint_trust_level: str = "local",
        endpoint_verified: bool = False,
        status: str = "active",
        endpoint_enabled: bool = True,
        replication_class: str = "FIELD_OPERATIONAL",
        audit_actor: str = "system",
        _connection: sqlite3.Connection | None = None,
    ) -> LocalUserEntry:
        now = _utc_now_iso()
        user = UserRecord(
            user_id=_new_record_id("user"),
            display_name=str(display_name).strip(),
            status=status,
            home_region=str(home_region).strip(),
            is_local_to_station=True,
            retention_class=str(retention_class).strip() or "FIELD_OPERATIONAL",
            promotion_status=str(promotion_status).strip() or "LOCAL_ONLY",
            created_at=now,
            updated_at=now,
        )
        identity = IdentityRecord(
            identity_id=_new_record_id("identity"),
            user_id=user.user_id,
            identity_type=str(identity_type).strip() or "USER",
            display_name=str(identity_display_name or display_name).strip(),
            messaging_mode=str(messaging_mode).strip() or "BOTH",
            policy_id=None,
            status=status,
            created_at=now,
            updated_at=now,
        )

        endpoints: list[EndpointRecord] = []
        normalized_network = str(endpoint_network or "").strip().upper()
        normalized_address = str(endpoint_address or "").strip()
        if normalized_network == "APRS":
            normalized_address = normalize_aprs_address(normalized_address)
        if normalized_network and normalized_address:
            if endpoint_verified and not has_assigned_ehn_identity(
                str(identity_display_name or ""), user.user_id, user.retention_class,
            ):
                raise DirectoryVerificationError("Assign an EHN Identity before verifying an endpoint.")
            endpoints.append(
                EndpointRecord(
                    endpoint_id=_new_record_id("endpoint"),
                    identity_id=identity.identity_id,
                    network=normalized_network,
                    native_address=normalized_address,
                    verified=bool(endpoint_verified),
                    enabled=endpoint_enabled,
                    priority=100,
                    trust_level=str(endpoint_trust_level).strip() or "local",
                    replication_class=replication_class,
                    last_verified_at=now if endpoint_verified else None,
                    capability_tags="",
                    updated_at=now,
                )
            )

        with (closing(self._connect()) if _connection is None else nullcontext(_connection)) as connection:
            connection.execute(
                """
                INSERT INTO users (
                    user_id, display_name, status, home_region, is_local_to_station,
                    retention_class, promotion_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user.user_id,
                    user.display_name,
                    user.status,
                    user.home_region,
                    _normalize_bool(user.is_local_to_station),
                    user.retention_class,
                    user.promotion_status,
                    user.created_at,
                    user.updated_at,
                ),
            )
            connection.execute(
                """
                INSERT INTO identities (
                    identity_id, user_id, identity_type, display_name, messaging_mode,
                    policy_id, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    identity.identity_id,
                    identity.user_id,
                    identity.identity_type,
                    identity.display_name,
                    identity.messaging_mode,
                    identity.policy_id,
                    identity.status,
                    identity.created_at,
                    identity.updated_at,
                ),
            )
            for endpoint in endpoints:
                connection.execute(
                    """
                    INSERT INTO endpoints (
                        endpoint_id, identity_id, network, native_address, verified,
                        enabled, priority, trust_level, replication_class,
                        last_verified_at, capability_tags, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        endpoint.endpoint_id,
                        endpoint.identity_id,
                        endpoint.network,
                        endpoint.native_address,
                        _normalize_bool(endpoint.verified),
                        _normalize_bool(endpoint.enabled),
                        endpoint.priority,
                        endpoint.trust_level,
                        endpoint.replication_class,
                        endpoint.last_verified_at,
                        endpoint.capability_tags,
                        endpoint.updated_at,
                    ),
                )

            self._upsert_replication_state(
                connection,
                record_type="user",
                record_id=user.user_id,
                last_modified_at=now,
                replication_class=replication_class,
                promotion_state=user.promotion_status,
            )
            self._upsert_replication_state(
                connection,
                record_type="identity",
                record_id=identity.identity_id,
                last_modified_at=now,
                replication_class=replication_class,
                promotion_state=user.promotion_status,
            )
            for endpoint in endpoints:
                self._upsert_replication_state(
                    connection,
                    record_type="endpoint",
                    record_id=endpoint.endpoint_id,
                    last_modified_at=now,
                    replication_class=endpoint.replication_class,
                    promotion_state=user.promotion_status,
                )
            self._record_audit_event(
                connection,
                actor=audit_actor,
                action="create_local_user",
                subject_type="user",
                subject_id=user.user_id,
                summary=f"Created local directory user {user.display_name}.",
                details={
                    "identity_id": identity.identity_id,
                    "promotion_status": user.promotion_status,
                    "endpoint_count": len(endpoints),
                },
            )
            if _connection is None:
                connection.commit()

        return LocalUserEntry(user=user, identity=identity, endpoints=tuple(endpoints))

    def list_local_users(
        self,
        *,
        promotion_status: str | None = None,
        retention_class: str | None = None,
        exclude_retention_classes: tuple[str, ...] = (),
    ) -> list[LocalUserEntry]:
        return self.list_users(
            local_only=True,
            promotion_status=promotion_status,
            retention_class=retention_class,
            exclude_retention_classes=exclude_retention_classes,
        )

    def create_provisional_sender(
        self,
        *,
        display_name: str,
        network: str,
        native_address: str,
        actor_class: str,
        messaging_mode: str,
        rcs_name: str = "",
        capability_tags: str = "",
        gateway_id: str = "",
        notes: str = "",
    ) -> LocalUserEntry:
        # Provisional records use the canonical id as their identity label so operator views never show a placeholder name.
        user_id = _new_record_id("user")
        payload = {
            "user": {
                "user_id": user_id,
                "display_name": str(display_name).strip() or "Unknown sender",
                "status": "observed",
                "home_region": str(gateway_id).strip(),
                "is_local_to_station": True,
                "retention_class": "FIELD_OBSERVED",
                "promotion_status": "LOCAL_ONLY",
            },
            "identity": {
                "display_name": user_id,
                "identity_type": "DEVICE" if str(actor_class).strip().lower() == "device" else "USER",
                "messaging_mode": str(messaging_mode).strip() or "BOTH",
                "policy_id": "provisional-observed",
            },
            "profile": {
                "personal": {
                    "member_status": "Observed",
                    "home_location_text": str(gateway_id).strip(),
                },
                "identity": {
                    "routing_notes": str(notes).strip(),
                    "rcs_name": str(rcs_name).strip(),
                },
                "notes": {
                    "operator_notes": str(notes).strip(),
                },
            },
            "endpoints": ([
                {
                    "network": str(network).strip().upper(),
                    "native_address": str(native_address).strip(),
                    "verified": False,
                    "enabled": False,
                    "priority": 100,
                    "trust_level": "provisional",
                    "replication_class": "FIELD_OBSERVED",
                    "capability_tags": str(capability_tags).strip(),
                    "metadata": {
                        "gateway_id": str(gateway_id).strip(),
                        "actor_class": str(actor_class).strip().lower() or "person",
                    },
                }
            ] if str(network).strip() and str(native_address).strip() else []),
        }
        return self.save_directory_user(payload, audit_actor="router", audit_action="create_provisional_sender")

    def delete_directory_user(
        self, user_id: str, *, audit_actor: str = "system", audit_action: str = "delete_directory_user",
        _connection: sqlite3.Connection | None = None,
    ) -> bool:
        normalized_user_id = str(user_id or "").strip()
        if not normalized_user_id:
            return False

        with (closing(self._connect()) if _connection is None else nullcontext(_connection)) as connection:
            row = connection.execute(
                """
                SELECT u.display_name
                FROM users u
                WHERE u.user_id = ?
                LIMIT 1
                """,
                (normalized_user_id,),
            ).fetchone()
            if row is None:
                return False

            display_name = str(row[0] or normalized_user_id)
            identity_rows = connection.execute(
                "SELECT identity_id FROM identities WHERE user_id = ? ORDER BY updated_at DESC, identity_id",
                (normalized_user_id,),
            ).fetchall()
            identity_ids = [str(identity_row[0]) for identity_row in identity_rows]

            endpoint_ids: list[str] = []
            if identity_ids:
                identity_placeholders = ", ".join("?" for _ in identity_ids)
                endpoint_rows = connection.execute(
                    f"SELECT endpoint_id FROM endpoints WHERE identity_id IN ({identity_placeholders})",
                    tuple(identity_ids),
                ).fetchall()
                endpoint_ids = [str(endpoint_row[0]) for endpoint_row in endpoint_rows]

            if endpoint_ids:
                endpoint_placeholders = ", ".join("?" for _ in endpoint_ids)
                connection.execute(
                    f"DELETE FROM endpoint_metadata WHERE endpoint_id IN ({endpoint_placeholders})",
                    tuple(endpoint_ids),
                )
                connection.execute(
                    f"DELETE FROM replication_state WHERE record_type = 'endpoint' AND record_id IN ({endpoint_placeholders})",
                    tuple(endpoint_ids),
                )

            if identity_ids:
                identity_placeholders = ", ".join("?" for _ in identity_ids)
                connection.execute(
                    f"DELETE FROM endpoints WHERE identity_id IN ({identity_placeholders})",
                    tuple(identity_ids),
                )
                connection.execute(
                    f"DELETE FROM identity_profiles WHERE identity_id IN ({identity_placeholders})",
                    tuple(identity_ids),
                )
                connection.execute(
                    f"DELETE FROM replication_state WHERE record_type = 'identity' AND record_id IN ({identity_placeholders})",
                    tuple(identity_ids),
                )
                connection.execute(
                    f"DELETE FROM identities WHERE identity_id IN ({identity_placeholders})",
                    tuple(identity_ids),
                )

            connection.execute("DELETE FROM aprs_user_settings WHERE user_id = ?", (normalized_user_id,))
            connection.execute("DELETE FROM user_profiles WHERE user_id = ?", (normalized_user_id,))
            connection.execute(
                "DELETE FROM replication_state WHERE record_type = 'user' AND record_id = ?",
                (normalized_user_id,),
            )
            connection.execute("DELETE FROM users WHERE user_id = ?", (normalized_user_id,))
            self._record_audit_event(
                connection,
                actor=audit_actor,
                action=audit_action,
                subject_type="user",
                subject_id=normalized_user_id,
                summary=f"Deleted directory user {display_name}.",
                details={
                    "identity_ids": identity_ids,
                    "identity_count": len(identity_ids),
                    "endpoint_count": len(endpoint_ids),
                    "display_name": display_name,
                },
            )
            if _connection is None:
                connection.commit()
        return True

    def reset_directory_users(self, *, audit_actor: str = "system", include_audit: bool = False) -> dict[str, int]:
        with closing(self._connect()) as connection:
            counts = {
                "users": int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]),
                "identities": int(connection.execute("SELECT COUNT(*) FROM identities").fetchone()[0]),
                "endpoints": int(connection.execute("SELECT COUNT(*) FROM endpoints").fetchone()[0]),
            }
            connection.execute("DELETE FROM endpoint_metadata")
            connection.execute("DELETE FROM endpoints")
            connection.execute("DELETE FROM identity_profiles")
            connection.execute("DELETE FROM identities")
            connection.execute("DELETE FROM aprs_user_settings")
            connection.execute("DELETE FROM user_profiles")
            connection.execute("DELETE FROM users")
            connection.execute("DELETE FROM replication_state")
            if include_audit:
                connection.execute("DELETE FROM audit_log")
            self._record_audit_event(
                connection,
                actor=audit_actor,
                action="reset_directory_users",
                subject_type="directory",
                subject_id=str(self._database_path),
                summary="Cleared directory user records.",
                details={**counts, "include_audit": include_audit},
            )
            connection.commit()
        return counts

    def seed_directory_users(self, rows: list[dict[str, object]], *, audit_actor: str = "system") -> list[LocalUserEntry]:
        saved: list[LocalUserEntry] = []
        for row in rows:
            saved.append(self.save_directory_user(row, audit_actor=audit_actor, audit_action="seed_directory_user"))
        return saved

    def _build_profile(
        self,
        connection: sqlite3.Connection,
        user: UserRecord,
        identity: IdentityRecord,
        endpoints: list[EndpointRecord],
    ) -> dict[str, object]:
        user_profile_row = connection.execute(
            """
             SELECT given_name, family_name, email, phone_primary, preferred_language, home_location_text,
                 latitude, longitude, member_status, operator_notes, teams_csv,
                   roles_csv, active_group_member, last_active_at
            FROM user_profiles
            WHERE user_id = ?
            """,
            (user.user_id,),
        ).fetchone()
        identity_profile_row = connection.execute(
            "SELECT routing_notes, rcs_name FROM identity_profiles WHERE identity_id = ?",
            (identity.identity_id,),
        ).fetchone()
        endpoint_meta_by_network: dict[str, dict[str, str]] = {}
        for endpoint in endpoints:
            meta_rows = connection.execute(
                "SELECT meta_key, meta_value FROM endpoint_metadata WHERE endpoint_id = ? ORDER BY meta_key",
                (endpoint.endpoint_id,),
            ).fetchall()
            endpoint_meta_by_network[endpoint.network] = {str(row[0]): str(row[1]) for row in meta_rows}

        teams = []
        roles = []
        active_group_member = False
        if user_profile_row:
            teams = [item for item in str(user_profile_row[10] or "").split("|") if item]
            roles = [item for item in str(user_profile_row[11] or "").split("|") if item]
            active_group_member = bool(user_profile_row[12])

        aprs_row = connection.execute(
            "SELECT settings_json, revision, updated_at FROM aprs_user_settings WHERE user_id = ?", (user.user_id,),
        ).fetchone()
        aprs_settings = json.loads(aprs_row[0]) if aprs_row else {"messages": [], "positions": [], "execution_enabled": False}
        aprs_settings.update({"revision": aprs_row[1] if aprs_row else 0, "updated_at": aprs_row[2] if aprs_row else None})
        return {
            "aprs": aprs_settings,
            "personal": {
                "display_name": user.display_name,
                "given_name": str(user_profile_row[0]) if user_profile_row else "",
                "family_name": str(user_profile_row[1]) if user_profile_row else "",
                "email": str(user_profile_row[2]) if user_profile_row else "",
                "phone_primary": str(user_profile_row[3]) if user_profile_row else "",
                "preferred_language": str(user_profile_row[4] or "en") if user_profile_row else "en",
                "home_region": user.home_region,
                "home_location_text": str(user_profile_row[5]) if user_profile_row else "",
                "lat": user_profile_row[6] if user_profile_row else None,
                "lon": user_profile_row[7] if user_profile_row else None,
                "member_status": str(user_profile_row[8]) if user_profile_row else "",
                "general_status": user.status,
                "last_active_at": str(user_profile_row[13]) if user_profile_row and user_profile_row[13] else user.updated_at,
            },
            "identity": {
                "primary_identity_label": identity.display_name,
                "identity_type": identity.identity_type,
                "messaging_mode": identity.messaging_mode,
                "policy_profile": identity.policy_id or "",
                "routing_notes": str(identity_profile_row[0]) if identity_profile_row else "",
                "rcs_name": str(identity_profile_row[1]) if identity_profile_row else "",
            },
            "teams": {
                "teams": teams,
                "roles": roles,
                "active_group_member": active_group_member,
            },
            "presence": {
                "current_best_route": endpoints[0].network if endpoints else "",
                "last_seen_by_network": {endpoint.network: endpoint.updated_at or endpoint.last_verified_at or "" for endpoint in endpoints},
                "presence_state": "Configured" if endpoints else "No current observations",
            },
            "review": {
                "record_origin": self._origin_station_id,
                "replication_class": endpoints[0].replication_class if endpoints else user.retention_class,
                "promotion_status": user.promotion_status,
                "conflict_flag": False,
            },
            "notes": {
                "operator_notes": str(user_profile_row[9]) if user_profile_row else "",
            },
            "endpoint_metadata": endpoint_meta_by_network,
        }

    def _find_latest_identity_id(self, connection: sqlite3.Connection, user_id: str) -> str | None:
        row = connection.execute(
            """
            SELECT identity_id
            FROM identities
            WHERE user_id = ?
            ORDER BY updated_at DESC, identity_id DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        return str(row[0] or "").strip() or None

    def _save_profile_tables(
        self,
        connection: sqlite3.Connection,
        *,
        user_id: str,
        identity_id: str,
        profile: dict[str, object],
        updated_at: str,
    ) -> None:
        personal = profile.get("personal") if isinstance(profile.get("personal"), dict) else {}
        identity_profile = profile.get("identity") if isinstance(profile.get("identity"), dict) else {}
        teams = profile.get("teams") if isinstance(profile.get("teams"), dict) else {}
        notes = profile.get("notes") if isinstance(profile.get("notes"), dict) else {}

        connection.execute(
            """
            INSERT INTO user_profiles (
                user_id, given_name, family_name, email, phone_primary,
                preferred_language, home_location_text, latitude, longitude, member_status,
                operator_notes, teams_csv, roles_csv, active_group_member, last_active_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                given_name = excluded.given_name,
                family_name = excluded.family_name,
                email = excluded.email,
                phone_primary = excluded.phone_primary,
                preferred_language = excluded.preferred_language,
                home_location_text = excluded.home_location_text,
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                member_status = excluded.member_status,
                operator_notes = excluded.operator_notes,
                teams_csv = excluded.teams_csv,
                roles_csv = excluded.roles_csv,
                active_group_member = excluded.active_group_member,
                last_active_at = excluded.last_active_at
            """,
            (
                user_id,
                str(personal.get("given_name") or "").strip(),
                str(personal.get("family_name") or "").strip(),
                str(personal.get("email") or "").strip(),
                str(personal.get("phone_primary") or "").strip(),
                str(personal.get("preferred_language") or "en").strip() or "en",
                str(personal.get("home_location_text") or "").strip(),
                personal.get("lat"),
                personal.get("lon"),
                str(personal.get("member_status") or "").strip(),
                str(notes.get("operator_notes") or "").strip(),
                "|".join(str(item).strip() for item in (teams.get("teams") or []) if str(item).strip()),
                "|".join(str(item).strip() for item in (teams.get("roles") or []) if str(item).strip()),
                _normalize_bool(bool(teams.get("active_group_member"))),
                str(personal.get("last_active_at") or updated_at),
            ),
        )
        connection.execute(
            """
            INSERT INTO identity_profiles (identity_id, routing_notes, rcs_name)
            VALUES (?, ?, ?)
            ON CONFLICT(identity_id) DO UPDATE SET
                routing_notes = excluded.routing_notes,
                rcs_name = excluded.rcs_name
            """,
            (
                identity_id,
                str(identity_profile.get("routing_notes") or "").strip(),
                str(identity_profile.get("rcs_name") or "").strip(),
            ),
        )

    def _replace_endpoints(
        self,
        connection: sqlite3.Connection,
        *,
        identity_id: str,
        endpoints: list[object],
        updated_at: str,
    ) -> None:
        existing_rows = connection.execute(
            "SELECT endpoint_id FROM endpoints WHERE identity_id = ?",
            (identity_id,),
        ).fetchall()
        existing_ids = [str(row[0]) for row in existing_rows]
        if existing_ids:
            placeholders = ", ".join("?" for _ in existing_ids)
            connection.execute(
                f"DELETE FROM endpoint_metadata WHERE endpoint_id IN ({placeholders})",
                tuple(existing_ids),
            )
        connection.execute("DELETE FROM endpoints WHERE identity_id = ?", (identity_id,))

        for raw_endpoint in endpoints:
            if not isinstance(raw_endpoint, dict):
                continue
            network = str(raw_endpoint.get("network") or "").strip().upper()
            native_address = str(raw_endpoint.get("native_address") or "").strip()
            if not network or not native_address:
                continue
            if network == "APRS":
                native_address = normalize_aprs_address(native_address)
            endpoint_id = str(raw_endpoint.get("endpoint_id") or "").strip() or _new_record_id("endpoint")
            verified = raw_endpoint.get("verified") in {True, "True", "true", 1, "1", "Yes", "yes"}
            enabled = verified or raw_endpoint.get("enabled") not in {False, "False", "false", 0, "0", "No", "no"}
            priority = int(raw_endpoint.get("priority") or 100)
            trust_level = str(raw_endpoint.get("trust_level") or "draft").strip() or "draft"
            replication_class = str(raw_endpoint.get("replication_class") or "TRUSTED_STATION").strip() or "TRUSTED_STATION"
            last_verified_at = str(raw_endpoint.get("last_verified_at") or "").strip() or None
            capability_tags = str(raw_endpoint.get("capability_tags") or "").strip()
            connection.execute(
                """
                INSERT INTO endpoints (
                    endpoint_id, identity_id, network, native_address, verified,
                    enabled, priority, trust_level, replication_class,
                    last_verified_at, capability_tags, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    endpoint_id,
                    identity_id,
                    network,
                    native_address,
                    _normalize_bool(verified),
                    _normalize_bool(enabled),
                    priority,
                    trust_level,
                    replication_class,
                    last_verified_at,
                    capability_tags,
                    updated_at,
                ),
            )
            self._upsert_replication_state(
                connection,
                record_type="endpoint",
                record_id=endpoint_id,
                last_modified_at=updated_at,
                replication_class=replication_class,
                promotion_state="ACTIVE",
            )

            metadata = raw_endpoint.get("metadata") if isinstance(raw_endpoint.get("metadata"), dict) else {}
            for meta_key, meta_value in metadata.items():
                connection.execute(
                    """
                    INSERT INTO endpoint_metadata (
                        endpoint_meta_id, endpoint_id, meta_key, meta_value, updated_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        _new_record_id("endpoint-meta"),
                        endpoint_id,
                        str(meta_key).strip(),
                        str(meta_value).strip(),
                        updated_at,
                    ),
                )

    def _list_endpoints_for_identity(
        self,
        connection: sqlite3.Connection,
        identity_id: str,
    ) -> list[EndpointRecord]:
        rows = connection.execute(
            """
            SELECT endpoint_id, identity_id, network, native_address, verified,
                   enabled, priority, trust_level, replication_class,
                   last_verified_at, capability_tags, updated_at
            FROM endpoints
            WHERE identity_id = ?
            ORDER BY priority DESC, endpoint_id
            """,
            (identity_id,),
        ).fetchall()
        return [
            EndpointRecord(
                endpoint_id=row[0],
                identity_id=row[1],
                network=row[2],
                native_address=row[3],
                verified=bool(row[4]),
                enabled=bool(row[5]),
                priority=int(row[6]),
                trust_level=row[7],
                replication_class=row[8],
                last_verified_at=row[9],
                capability_tags=row[10],
                updated_at=row[11],
            )
            for row in rows
        ]

    def _upsert_replication_state(
        self,
        connection: sqlite3.Connection,
        *,
        record_type: str,
        record_id: str,
        last_modified_at: str,
        replication_class: str,
        promotion_state: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO replication_state (
                record_type, record_id, origin_station_id, origin_version,
                last_modified_at, sync_priority, replication_class,
                conflict_flag, promotion_state
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(record_type, record_id) DO UPDATE SET
                origin_station_id = excluded.origin_station_id,
                origin_version = excluded.origin_version,
                last_modified_at = excluded.last_modified_at,
                sync_priority = excluded.sync_priority,
                replication_class = excluded.replication_class,
                conflict_flag = excluded.conflict_flag,
                promotion_state = excluded.promotion_state
            """,
            (
                record_type,
                record_id,
                self._origin_station_id,
                1,
                last_modified_at,
                100,
                replication_class,
                0,
                promotion_state,
            ),
        )

    def _record_audit_event(
        self,
        connection: sqlite3.Connection,
        *,
        actor: str,
        action: str,
        subject_type: str,
        subject_id: str,
        summary: str,
        details: dict[str, object] | None = None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO audit_log (
                event_id, event_ts, actor, action, subject_type, subject_id,
                summary, source_station_id, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _new_record_id("audit"),
                _utc_now_iso(),
                str(actor).strip() or "system",
                str(action).strip() or "event",
                str(subject_type).strip() or "record",
                str(subject_id).strip(),
                str(summary).strip(),
                self._origin_station_id,
                json.dumps(details or {}, sort_keys=True),
            ),
        )

    def _entry_from_join_row(self, connection: sqlite3.Connection, row: sqlite3.Row | tuple[object, ...]) -> LocalUserEntry:
        user = UserRecord(
            user_id=row[0],
            display_name=row[1],
            status=row[2],
            home_region=row[3],
            is_local_to_station=bool(row[4]),
            retention_class=row[5],
            promotion_status=row[6],
            created_at=row[7],
            updated_at=row[8],
        )
        identity = IdentityRecord(
            identity_id=row[9],
            user_id=row[0],
            identity_type=row[10],
            display_name=row[11],
            messaging_mode=row[12],
            policy_id=row[13],
            status=row[14],
            created_at=row[15],
            updated_at=row[16],
        )
        endpoints = self._list_endpoints_for_identity(connection, identity.identity_id)
        profile = self._build_profile(connection, user, identity, endpoints)
        return LocalUserEntry(
            user=user,
            identity=identity,
            endpoints=tuple(endpoints),
            profile=profile,
            source_station=row[17],
            conflict_flag=bool(row[18]),
        )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._database_path, timeout=10.0)
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection