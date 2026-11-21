"""Capture the named OpenCode session through official export or its JSON output."""
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile

from generator import ExportError, freeze, require, run_cli
from snapshot import message_record, snapshot, text_part

NON_TEXT = {"reasoning", "file", "tool", "step-start", "step-finish", "snapshot", "patch",
            "agent", "retry", "compaction", "subtask"}


def flat_message(message, session_id, excluded):
    role = message["type"]
    require("info" not in message and "parts" not in message, "Mixed OpenCode message layouts.")
    require(message.get("sessionID", session_id) == session_id, "Cross-session OpenCode record.")
    mid = message["id"]
    require(isinstance(mid, str) and mid, "Missing OpenCode record ID.")
    if role in ("idle", "system"):
        excluded["record:" + role] += 1
        return role, mid, []
    if role == "user":
        require("content" not in message, "Unsupported OpenCode user content layout.")
        for field in ("files", "agents"):
            if field in message:
                require(isinstance(message[field], list), f"Expected OpenCode user {field} array.")
                if message[field]:
                    excluded["user:" + field] += len(message[field])
        return role, mid, [text_part(1, message["text"])]

    require(role == "assistant", f"Unknown OpenCode record type: {role}")
    require("text" not in message and isinstance(message.get("content"), list),
            "Expected OpenCode assistant content array.")
    parts = []
    for number, block in enumerate(message["content"], 1):
        kind = block["type"]
        require(block.get("sessionID", session_id) == session_id and block.get("messageID", mid) == mid,
                "OpenCode content belongs to a different message or session.")
        if kind == "text":
            parts.append(text_part(number, block["text"]))
        else:
            require(kind in ("tool", "reasoning"), f"Unknown OpenCode assistant block: {kind}")
            excluded[kind] += 1
    if not parts:
        excluded["record:assistant-without-text"] += 1
    return role, mid, parts


def legacy_message(message, session_id, excluded):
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
    return role, mid, parts


def project(data, session_id, source="OpenCode session export (stored role text)", version=None):
    info, messages = data["info"], data["messages"]
    require(info["id"] == session_id, "OpenCode export has a different session ID.")
    require(isinstance(messages, list) and messages, "Expected nonempty OpenCode messages array.")
    require(not info.get("revert"), "OpenCode session has an unresolved revert boundary.")
    require(isinstance(messages[0], dict), "OpenCode record 1: expected a message object.")
    flat = "type" in messages[0]
    records, excluded = [], Counter()
    for position, message in enumerate(messages, 1):
        try:
            require(isinstance(message, dict) and ("type" in message) == flat, "Mixed OpenCode message layouts.")
            if flat:
                role, mid, parts = flat_message(message, session_id, excluded)
            else:
                role, mid, parts = legacy_message(message, session_id, excluded)
        except (ExportError, KeyError, TypeError, AttributeError) as exc:
            raise ExportError(f"OpenCode record {position}: {exc}") from None
        if parts:
            records.append(message_record(position, mid, role, parts))
    return snapshot(source, session_id,
                    version or info.get("version", "unknown"), len(messages), excluded, records)


def read_database(path, session_id):
    # A single read transaction also sees committed WAL rows from the live app.
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("BEGIN")
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            require("session_v2" not in tables and {"session", "message", "part"} <= tables,
                    "Only the OpenCode 1.x SQLite layout is supported. Use CLI capture or --file with official JSON.")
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


def find_cli(explicit):
    if explicit:
        path = Path(explicit).expanduser().resolve()
        require(path.is_file(), "OpenCode CLI not found at --cli path.")
        return path
    names = ("opencode.exe", "opencode.cmd", "opencode-cli.exe") if os.name == "nt" else ("opencode",)
    for directory in os.get_exec_path():
        if Path(directory).is_absolute():
            for name in names:
                path = Path(directory) / name
                if path.is_file() and os.access(path, os.X_OK):
                    return path
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        path = Path(os.environ["LOCALAPPDATA"]) / "Programs/ai.opencode.desktop/resources/opencode-cli.exe"
        if path.is_file():
            return path
    raise ExportError("OpenCode CLI unavailable. Supply --cli with the executable path or --file with official JSON.")


def run_command(command, stdout):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stdout,
                              stderr=subprocess.PIPE, timeout=120, check=True)
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()[-1200:]
        raise ExportError(f"OpenCode command failed (exit {exc.returncode}): {detail}") from None
    except subprocess.TimeoutExpired:
        raise ExportError("OpenCode command timed out.") from None


def decode_export(raw):
    # json.loads normally discards earlier values of duplicate keys, including text.
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate OpenCode JSON field: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique_fields)


def capture_cli(executable, session_id):
    output = run_command([executable, "--version"], subprocess.PIPE).stdout.decode("utf-8").strip()
    version = re.fullmatch(r"(?:opencode\s+)?v?([12])\.(\d+)\.(\d+)(?:[-+][\w.+-]+)?", output, re.I)
    require(version, "Unsupported OpenCode CLI version. Supply a supported official JSON export with --file.")
    args = ["session", "export"] if version[1] == "2" else ["export"]
    # A binary file avoids PowerShell recoding and pipe truncation on large exports.
    with tempfile.TemporaryFile() as raw:
        run_command([executable, *args, session_id], raw)
        raw.seek(0)
        data = decode_export(raw.read().decode("utf-8-sig"))
    return project(data, session_id, "OpenCode CLI " + " ".join(args), output)


def capture(args):
    require(re.fullmatch(r"ses_[a-zA-Z0-9_-]+", args.session_id), "Invalid OpenCode session ID.")
    if args.file:
        result = project(decode_export(Path(args.file).read_bytes()), args.session_id)
    elif args.database:
        result = project(read_database(args.database, args.session_id), args.session_id,
                         "OpenCode SQLite read transaction (stored role text)")
    else:
        result = capture_cli(find_cli(args.cli), args.session_id)
    return freeze(result, args)


def configure(command):
    command.add_argument("--session-id", required=True)
    source = command.add_mutually_exclusive_group()
    source.add_argument("--cli", help="Path to the OpenCode CLI executable (auto-discovered by default)")
    source.add_argument("--file", help="Explicit official JSON export")
    source.add_argument("--database", help="Explicit legacy OpenCode SQLite database (read-only)")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
