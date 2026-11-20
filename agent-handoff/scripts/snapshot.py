"""Construct the generator's format-1 input, one source message per file."""
from datetime import datetime, timezone

from generator import require


def message_record(position, identifier, role, parts):
    require(isinstance(identifier, str) and identifier, "Missing source message ID.")
    require(role in ("assistant", "user"), "Unsupported message role.")
    return {"id": identifier, "sourcePosition": position, "messages": [
        {"id": identifier, "itemPosition": 1, "role": role, "parts": parts}
    ]}


def text_part(position, value):
    require(isinstance(value, str), "Text content must be a string.")
    return {"position": position, "text": value}


def snapshot(source, identifier, version, count, excluded, records):
    require(records, "The selected source returned no supported User/Assistant text.")
    return {"format": 1, "roleAwarePartLabels": True, "source": source, "threadId": identifier, "server": version,
            "capturedAt": datetime.now(timezone.utc).isoformat(), "sourceTurnCount": count,
            "excluded": dict(excluded), "turns": records}
