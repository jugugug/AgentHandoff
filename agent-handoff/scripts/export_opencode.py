"""Capture the named OpenCode session through official export or its JSON output."""
from collections import Counter
import json
from pathlib import Path
import re
from contextlib import closing
import sqlite3
import sys

from generator import ExportError, freeze, require, run_cli
from snapshot import message_record, snapshot, text_part

NON_TEXT = {"reasoning", "file", "tool", "step-start", "step-finish", "snapshot", "patch",
            "agent", "retry", "compaction", "subtask"}


def project(data, session_id, source="OpenCode session export (stored role text)"):
    info, messages = data["info"], data["messages"]
    require(info["id"] == session_id, "OpenCode export has a different session ID.")
    require(isinstance(messages, list), "Expected OpenCode messages array.")
    # An undo may leave later messages in storage until cleanup.
    require(not info.get("revert"), "OpenCode session has an unresolved revert boundary.")
    records, excluded = [], Counter()
    for position, message in enumerate(messages, 1):
        header = message["info"]
        require(header["sessionID"] == session_id, "Cross-session OpenCode message.")
        role, mid = header["role"], header["id"]
        require(role in ("user", "assistant"), "Unknown OpenCode message role.")
        require(isinstance(message["parts"], list), "Expected OpenCode parts array.")
        parts = []
        for number, part in enumerate(message["parts"], 1):
            require(part["sessionID"] == session_id and part["messageID"] == mid,
                    "OpenCode part belongs to a different message or session.")
            kind = part["type"]
            if kind == "text":
                parts.append(text_part(number, part["text"]))
            else:
                require(kind in NON_TEXT, f"Unknown OpenCode part: {kind}")
                excluded[kind] += 1
        if parts:
            records.append(message_record(position, mid, role, parts))
    return snapshot(source, session_id,
                    info.get("version", "unknown"), len(messages), excluded, records)


def read_database(path, session_id):
    # A single read transaction also sees committed WAL rows from the live app.
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT version, revert FROM session WHERE id=?", (session_id,)).fetchone()
            require(row, "No matching session in this OpenCode database.")
            info = {"id": session_id, "version": row[0], "revert": json.loads(row[1]) if row[1] else None}
            messages = {}
            previous = None
            for mid, created, raw in db.execute(
                "SELECT id,time_created,data FROM message WHERE session_id=? ORDER BY time_created", (session_id,)
            ):
                require(created != previous, "Ambiguous message timestamp order; supply the official JSON export.")
                previous = created
                header = json.loads(raw)
                header.update(id=mid, sessionID=session_id)
                messages[mid] = {"info": header, "parts": []}
            for mid, raw in db.execute(
                "SELECT message_id,data FROM part WHERE session_id=? ORDER BY message_id,id", (session_id,)
            ):
                require(mid in messages, "Orphan OpenCode part.")
                part = json.loads(raw)
                part.update(messageID=mid, sessionID=session_id)
                messages[mid]["parts"].append(part)
    except sqlite3.Error as exc:
        raise ExportError(f"Cannot read OpenCode session database: {exc}") from None
    return {"info": info, "messages": list(messages.values())}


def capture(args):
    require(re.fullmatch(r"ses_[a-zA-Z0-9_-]+", args.session_id), "Invalid OpenCode session ID.")
    if args.file:
        data = json.loads(Path(args.file).read_bytes())
        result = project(data, args.session_id)
    else:
        result = project(read_database(args.database, args.session_id), args.session_id,
                         "OpenCode SQLite read transaction (stored role text)")
    return freeze(result, args)


def configure(command):
    command.add_argument("--session-id", required=True)
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", help="Explicit official JSON export")
    source.add_argument("--database", help="Explicit existing OpenCode SQLite database (read-only)")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
