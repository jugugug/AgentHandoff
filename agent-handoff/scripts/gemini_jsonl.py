"""Replay the main-session JSONL records written by Gemini CLI 0.70.0."""
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
from uuid import UUID

from generator import ExportError, require


def decode_line(line):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON field.")
            result[key] = value
        return result

    value = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(value, dict), "Expected a Gemini log record object.")
    return value


def locate(session_id):
    try:
        canonical = str(UUID(session_id))
    except ValueError:
        raise ExportError("Supply the full Gemini session UUID or an explicit --jsonl file.") from None
    require(session_id == canonical, "Use the full lowercase Gemini session UUID.")
    home = Path(os.environ.get("GEMINI_CLI_HOME") or Path.home())
    if os.environ.get("SANDBOX") == "sandbox-exec":
        home = home / ".cache"
    directory = home / ".gemini/tmp"
    matches = []
    # The suffix is only a shortlist. Compare the full ID inside every candidate.
    for path in directory.glob(f"*/chats/session-*-{canonical[:8]}.jsonl"):
        with path.open("rb") as stream:
            header = decode_line(stream.readline())
        if header.get("sessionId") == canonical and header.get("kind", "main") == "main":
            matches.append(path)
    require(len(matches) == 1, f"Found {len(matches)} main logs for the full UUID. Supply the exact --jsonl file.")
    return matches[0]


def frozen_prefix(path):
    # The recorder appends newline-terminated records and can replace the file on recovery.
    # Fix the byte boundary at open. Later complete appends belong to the next export.
    with path.open("rb", buffering=0) as stream:
        initial = os.fstat(stream.fileno())
        raw = stream.read(initial.st_size)
        require(len(raw) == initial.st_size and raw.endswith(b"\n"),
                "Incomplete Gemini JSONL snapshot. Retry after the current record finishes writing.")
        stream.seek(0)
        view = memoryview(raw)
        block_size = 1024 * 1024
        for start in range(0, len(view), block_size):
            block = view[start:start + block_size]
            require(stream.read(len(block)) == block, "Gemini log changed during capture. Retry with the same session.")
        require(os.path.samestat(initial, path.stat()), "Gemini log replaced during capture; retry.")
    return raw


META = {"sessionId", "projectHash", "kind", "startTime", "lastUpdated", "messages",
        "directories", "summary", "memoryScratchpad"}
ROLES = {"user", "gemini", "info", "warning", "error"}


def store_message(messages, msg):
    require(isinstance(msg, dict) and isinstance(msg.get("id"), str) and msg["id"], "Missing message ID.")
    require(msg.get("type") in ROLES and "content" in msg, "Unsupported message type or missing content.")
    allowed = {"type", "id", "content", "displayContent", "timestamp"}
    if msg["type"] == "gemini":
        allowed.update(("toolCalls", "thoughts", "tokens", "model"))
    require(msg.keys() <= allowed, "Unknown Gemini message field.")
    messages[msg["id"]] = msg  # A full revision keeps the original insertion position.


def patch_messages(messages, patch):
    require(isinstance(patch, dict) and patch and
            patch.keys() <= {"id", "content", "toolCalls", "updates", "removeIds", "orderIds"},
            "Unsupported Gemini message patch.")
    direct = {k: patch[k] for k in ("id", "content", "toolCalls") if k in patch}
    updates = patch.get("updates", [])
    require(isinstance(updates, list), "Invalid updates list.")
    for update in ([direct] if direct else []) + updates:
        require(isinstance(update, dict) and update.keys() <= {"id", "content", "toolCalls"}
                and update.get("id") in messages, "Invalid update or unknown message ID.")
        target = messages[update["id"]]
        if "content" in update:
            target["content"] = update["content"]
        if "toolCalls" in update:
            calls = {c["id"]: c for c in target.get("toolCalls", [])}
            require(isinstance(update["toolCalls"], list), "Invalid tool result patches.")
            for tc in update["toolCalls"]:
                require(tc.keys() == {"id", "result"} and tc["id"] in calls, "Unknown tool result patch.")
                calls[tc["id"]]["result"] = tc["result"]
    for key in ("removeIds", "orderIds"):
        ids = patch.get(key, [])
        require(isinstance(ids, list) and len(ids) == len(set(ids)) and all(i in messages for i in ids),
                f"Invalid {key} in Gemini patch.")
        for mid in ids:
            value = messages.pop(mid)
            if key == "orderIds":
                messages[mid] = value  # Unlisted entries retain their order before this suffix.


def replay(raw, expected_id):
    messages, edits = {}, Counter()
    identity = None
    for number, line in enumerate(BytesIO(raw), 1):
        if not line.strip():
            continue
        try:
            record = decode_line(line)
            if identity is None:
                sid, project = record.get("sessionId"), record.get("projectHash")
                require(isinstance(sid, str) and sid and isinstance(project, str) and project,
                        "Missing session header.")
                require(expected_id is None or expected_id == sid, "Session ID differs from selected session.")
                identity = sid, project
            if "sessionId" in record or "$set" in record:
                if "$set" in record:
                    require(len(record) == 1, "Ambiguous metadata update.")
                    meta = record["$set"]
                    edits["log:metadata-update"] += 1
                else:
                    meta = record
                require(isinstance(meta, dict) and meta.keys() <= META, "Unknown session metadata layout.")
                require((meta.get("sessionId", identity[0]), meta.get("projectHash", identity[1])) == identity
                        and meta.get("kind", "main") == "main", "Session identity changed or subagent log selected.")
                if "messages" in meta:
                    require(isinstance(meta["messages"], list), "Invalid checkpoint messages.")
                    if "$set" in record:
                        messages.clear()
                    for msg in meta["messages"]:
                        store_message(messages, msg)
            elif set(record) == {"$patch"}:
                patch_messages(messages, record["$patch"])
                edits["log:patch"] += 1
            elif set(record) == {"$rewindTo"}:
                mid = record["$rewindTo"]
                require(mid in messages, "Unknown rewind target.")
                ids = list(messages)
                for removed in ids[ids.index(mid):]:
                    del messages[removed]
                edits["log:rewind"] += 1
            else:
                require(not any(k.startswith("$") for k in record), "Unknown Gemini log operation.")
                store_message(messages, record)
        except (KeyError, TypeError, ValueError, AttributeError, ExportError) as exc:
            raise ExportError(f"Gemini JSONL line {number}: {exc}") from None
    require(identity, "Missing Gemini session header.")
    return identity[0], messages, edits
