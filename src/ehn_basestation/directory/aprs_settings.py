from __future__ import annotations

import math
from typing import Any

POSITION_FIELDS = {
    "geofence": {"latitude", "longitude", "transition", "entry_radius", "exit_radius", "duration"},
    "proximity": {"latitude", "longitude", "transition", "entry_radius", "exit_radius"},
    "movement": {"distance", "baseline"},
    "stationary": {"duration", "distance", "observations"},
    "starts_moving": {"distance", "observations"},
    "not_observed": {"timeout"},
}


class APRSSettingsConflictError(ValueError):
    pass


def _text(value: object, label: str, *, limit: int) -> str:
    from ehn_basestation.core.message_policy import prepare_ham_plaintext

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required.")
    text = value.strip()
    if len(text) > limit:
        raise ValueError(f"{label} must be at most {limit} characters.")
    result = prepare_ham_plaintext(network="aprs", text=text)
    if not result.accepted:
        raise ValueError(f"{label} rejected by plaintext policy: {result.reason}.")
    return text


def validate_aprs_settings(payload: object, user_ids: set[str]) -> dict[str, Any]:
    if not isinstance(payload, dict) or set(payload) - {"messages", "positions", "revision", "execution_enabled"}:
        raise ValueError("APRS settings must contain only messages, positions and revision.")
    if payload.get("execution_enabled", False) is not False:
        raise ValueError("APRS rule execution is not available.")
    result: dict[str, Any] = {"messages": [], "positions": [], "execution_enabled": False}
    triggers: set[str] = set()
    for kind in ("messages", "positions"):
        rules = payload.get(kind)
        if not isinstance(rules, list):
            raise ValueError(f"{kind} must be a list.")
        for index, rule in enumerate(rules):
            label = f"{kind} entry {index + 1}"
            if not isinstance(rule, dict):
                raise ValueError(f"{label} must be an object.")
            fields: set[str] = set()
            if kind == "positions":
                event_type = rule.get("type")
                if not isinstance(event_type, str) or event_type not in POSITION_FIELDS:
                    raise ValueError(f"{label}: choose a supported position event.")
                fields = set(POSITION_FIELDS[event_type])
                if event_type == "movement" and rule.get("baseline") == "explicit":
                    fields.update({"baseline_latitude", "baseline_longitude"})
            allowed = fields | {"response", "recipient1", "recipient2", "recipient3", "cooldown"}
            allowed.add("input" if kind == "messages" else "type")
            if set(rule) - allowed:
                raise ValueError(f"{label} contains unsupported or irrelevant fields.")
            normalized: dict[str, Any] = {
                "response": _text(rule.get("response"), f"{label} output message", limit=1024),
            }
            recipients: list[str] = []
            for number in (1, 2, 3):
                value = rule.get(f"recipient{number}", "")
                if not isinstance(value, str):
                    raise ValueError(f"{label}: recipient must be an EHN user ID.")
                if value:
                    if value not in user_ids:
                        raise ValueError(f"{label}: recipient {value} is not in the EHN directory.")
                    if value in recipients:
                        raise ValueError(f"{label}: recipients must be distinct.")
                    recipients.append(value)
                normalized[f"recipient{number}"] = value
            if not normalized["recipient1"]:
                raise ValueError(f"{label}: EHN recipient 1 is required.")
            if kind == "messages":
                trigger = _text(rule.get("input"), f"{label} input message", limit=67)
                if any(ord(char) < 32 or char in "{|~" for char in trigger):
                    raise ValueError(f"{label}: input must be printable APRS message text.")
                if trigger.casefold() in triggers:
                    raise ValueError(f"{label}: duplicate incoming message.")
                triggers.add(trigger.casefold())
                normalized["input"] = trigger
            else:
                normalized["type"] = rule["type"]
            for field in fields | {"cooldown"}:
                value = rule.get(field)
                optional_dwell = kind == "positions" and rule["type"] == "geofence" and field == "duration"
                if optional_dwell and value in (None, ""):
                    value = 0
                if field in {"transition", "baseline"}:
                    choices = {"entry", "exit", "both"} if field == "transition" else {"last_alert", "explicit"}
                    if not isinstance(value, str) or value not in choices:
                        raise ValueError(f"{label}: {field} is required.")
                    normalized[field] = value
                    continue
                if isinstance(value, bool) or not isinstance(value, (str, int, float)) or value == "":
                    raise ValueError(f"{label}: {field} requires a number.")
                try:
                    number = float(value)
                except (ValueError, OverflowError) as error:
                    raise ValueError(f"{label}: {field} requires a number.") from error
                if not math.isfinite(number):
                    raise ValueError(f"{label}: {field} must be finite.")
                if "latitude" in field or "longitude" in field:
                    maximum = 90 if "latitude" in field else 180
                    valid = -maximum <= number <= maximum
                elif field == "cooldown" or optional_dwell:
                    valid = number >= 0
                else:
                    valid = number > 0
                if not valid or (field == "observations" and (not number.is_integer() or number < 2)):
                    raise ValueError(f"{label}: {field} is outside its allowed range.")
                normalized[field] = number
            if "entry_radius" in fields and normalized["exit_radius"] <= normalized["entry_radius"]:
                raise ValueError(f"{label}: exit radius must exceed entry radius to suppress jitter.")
            result[kind].append(normalized)
    return result
