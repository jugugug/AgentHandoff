"""Import the Content[] JSON written by Gemini CLI's /chat share command."""
from collections import Counter
import json
from pathlib import Path
import sys

from generator import digest, freeze, require, run_cli
from snapshot import message_record, snapshot, text_part

PAYLOADS = {"text", "functionCall", "functionResponse", "inlineData", "fileData",
            "executableCode", "codeExecutionResult"}


def project(raw):
    messages = json.loads(raw)
    require(isinstance(messages, list), "Expected the JSON array from Gemini /chat share.")
    records, excluded = [], Counter()
    for position, message in enumerate(messages, 1):
        role = message["role"]
        require(role in ("user", "model"), "Unknown Gemini role.")
        require(isinstance(message["parts"], list), "Expected Gemini parts array.")
        parts = []
        for number, part in enumerate(message["parts"], 1):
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
        if parts:
            records.append(message_record(position, str(position), "assistant" if role == "model" else "user", parts))
    # The official file has no session ID or client version. Identify the actual input.
    return snapshot("Gemini CLI /chat share JSON (model-context role text)", "file-sha256-" + digest(raw),
                    "unknown", len(messages), excluded, records)


def capture(args):
    return freeze(project(Path(args.file).read_bytes()), args)


def configure(command):
    command.add_argument("--file", required=True, help="User-selected Gemini CLI JSON export")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
