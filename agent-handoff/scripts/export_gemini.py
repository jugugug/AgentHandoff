"""Capture Gemini CLI native sessions or import an official /chat share JSON file."""
from collections import Counter
import json
from pathlib import Path
import sys

from gemini_jsonl import frozen_prefix, locate, replay
from generator import digest, freeze, require, run_cli
from snapshot import message_record, snapshot, text_part

PAYLOADS = {"text", "functionCall", "functionResponse", "inlineData", "fileData",
            "executableCode", "codeExecutionResult"}


def read_parts(items, excluded):
    parts = []
    for number, part in enumerate(items, 1):
        require(isinstance(part, dict), "Expected Gemini Part object.")
        require(set(part) <= PAYLOADS | {"thought", "thoughtSignature", "videoMetadata"},
                "Unknown Gemini Part field.")
        kinds = PAYLOADS.intersection(part)
        if not kinds and "thoughtSignature" in part:
            excluded["thoughtSignature"] += 1
            continue
        require(len(kinds) == 1, "Ambiguous or missing Gemini Part payload.")
        kind = kinds.pop()
        require(type(part.get("thought", False)) is bool, "Invalid Gemini thought flag.")
        if part.get("thought"):
            excluded["thought"] += 1
        elif kind == "text":
            parts.append(text_part(number, part["text"]))
        else:
            excluded[kind] += 1
    return parts


def project(raw):
    messages = json.loads(raw)
    require(isinstance(messages, list), "Expected the JSON array from Gemini /chat share.")
    records, excluded = [], Counter()
    for position, message in enumerate(messages, 1):
        role = message["role"]
        require(role in ("user", "model"), "Unknown Gemini role.")
        require(isinstance(message["parts"], list), "Expected Gemini parts array.")
        parts = read_parts(message["parts"], excluded)
        if parts:
            records.append(message_record(position, str(position), "assistant" if role == "model" else "user", parts))
    # The official file has no session ID or client version. Identify the actual input.
    return snapshot("Gemini CLI /chat share JSON (model-context role text)", "file-sha256-" + digest(raw),
                    "unknown", len(messages), excluded, records)


def project_native(raw, expected_id=None):
    sid, messages, excluded = replay(raw, expected_id)
    records = []
    for position, (mid, msg) in enumerate(messages.items(), 1):
        role = msg["type"]
        if role in ("info", "warning", "error"):
            excluded["record:" + role] += 1
            continue
        if "displayContent" in msg:
            excluded["displayContent"] += 1
        for key in ("thoughts", "toolCalls"):
            values = msg.get(key, [])
            require(isinstance(values, list), f"Invalid Gemini {key}.")
            if values:
                excluded[key] += len(values)
            if key == "toolCalls":
                results = sum(c.get("result") is not None for c in values)
                if results:
                    excluded["toolResults"] += results
        content = msg["content"]
        parts = content if isinstance(content, list) else [content]
        parts = [{"text": p} if isinstance(p, str) else p for p in parts]
        selected = read_parts(parts, excluded)
        # Gemini's isFunctionResponse classifies the entire user turn, including sibling text.
        if role == "user" and any("functionResponse" in p for p in parts):
            excluded["toolResponseTurn"] += 1
            if selected:
                excluded["toolResponseText"] += len(selected)
            continue
        if role == "user":
            visible = []
            for part in selected:
                # v0.70.0 emits these delimited parts inside user-role messages.
                value = part["text"].strip()
                for tag in ("session_context", "hook_context"):
                    if value.startswith(f"<{tag}>") and value.endswith(f"</{tag}>"):
                        excluded[tag] += 1
                        break
                else:
                    visible.append(part)
            selected = visible
        if selected:
            records.append(message_record(position, mid, "assistant" if role == "gemini" else "user", selected))
    return snapshot("Gemini CLI main JSONL (replayed message content)", sid, "unknown",
                    len(messages), excluded, records)


def capture(args):
    if args.file:
        return freeze(project(Path(args.file).read_bytes()), args)
    path = Path(args.jsonl) if args.jsonl else locate(args.session_id)
    return freeze(project_native(frozen_prefix(path), args.session_id), args)


def configure(command):
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", help="Official /chat share JSON export")
    source.add_argument("--jsonl", help="Exact main-session JSONL file")
    source.add_argument("--session-id", help="Full trusted Gemini session UUID")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
