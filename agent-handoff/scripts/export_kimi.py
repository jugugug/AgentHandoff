"""Capture the main wire of one exact Kimi Code session."""
import os
import re
import sys
from collections import Counter
from pathlib import Path

from generator import require, freeze, run_cli
from native_log import decode_json, frozen_bytes, rows, add_record
from snapshot import snapshot

NON_TEXT = {"think", "image_url", "audio_url", "video_url"}


def project(directory, sid):
    state = decode_json(frozen_bytes(directory / "state.json"))
    main = state["agents"]["main"]
    require(state["id"] == sid and state["version"] == 2 and main["type"] == "main",
            "Unexpected Kimi session identity or state format.")
    require(not state.get("forkedFrom") and not main.get("forkedFrom"), "Unsupported forked session.")
    stream = rows(frozen_bytes(directory / "agents/main/wire.jsonl"))
    header = next(stream)
    require(header["type"] == "metadata" and header["protocol_version"] == "1.5",
            "Expected Kimi wire protocol 1.5.")
    records, excluded = [], Counter()
    step = None
    blocks = []
    count = 1
    for count, row in enumerate(stream, 2):
        kind = row["type"]
        require(row.get("agentId", "main") == "main" or not kind.startswith("context."),
                "Foreign agent context in main wire.")
        if kind == "context.append_message":
            msg = row["message"]
            if msg["role"] == "user" and msg["origin"]["kind"] == "user":
                require(step is None, "Interleaved user prompt in open step.")
                add_record(records, count, msg["id"], "user", msg["content"], excluded, NON_TEXT)
            else:
                require(msg["role"] in ("user", "tool", "system"), "Unsupported appended message role.")
                if msg["role"] == "user":
                    origin = msg["origin"]["kind"]
                    require(origin in {"injection", "compaction_summary", "system_trigger", "task", "cron_job",
                                       "cron_missed", "hook_result", "retry"},
                            f"Unsupported prompt origin: {origin}")
                excluded[kind] += 1
        elif kind == "context.append_loop_event":
            event = row["event"]
            op = event["type"]
            if op == "step.begin":
                require(step is None and event["uuid"], "Overlapping steps.")
                step, blocks = event["uuid"], []
            elif op == "content.part":
                require(step is not None and step == event["stepUuid"], "Detached content part.")
                blocks.append(event["part"])
            elif op == "step.end":
                require(step is not None and step == event["uuid"], "Mismatched step end.")
                add_record(records, count, step, "assistant", blocks, excluded, NON_TEXT)
                step = None
            else:
                require(op in ("tool.call", "tool.result"), f"Unsupported Kimi loop event: {op}")
                excluded[op] += 1
        else:
            require(kind != "metadata" and (not kind.startswith("context.") or
                    kind == "context.apply_compaction"), f"Unsupported Kimi history change: {kind}")
            excluded[kind] += 1
    require(step is None, "Incomplete assistant step. Retry after the step closes.")
    return snapshot("Kimi Code", sid, "wire 1.5", count, excluded, records)


def capture(args):
    sid = args.session_id or os.environ.get("KIMI_CODE_SESSION_ID")
    require(sid and re.fullmatch(r"session_[a-zA-Z0-9_-]+", sid), "Supply the exact Kimi session ID.")
    root = Path(args.home or os.environ.get("KIMI_CODE_HOME") or Path.home() / ".kimi-code")
    matches = list((root / "sessions").glob("*/" + sid + "/state.json"))
    require(len(matches) == 1, "Missing or ambiguous Kimi session.")
    directory = matches[0].parent
    index = root / "session_index.jsonl"
    if index.is_file():
        latest = None
        for entry in rows(frozen_bytes(index)):
            if entry.get("sessionId") == sid:
                latest = entry
        if latest is not None:
            require(not latest.get("deleted"), "Kimi session has a deletion marker.")
            require(Path(latest["sessionDir"]).resolve() == directory.resolve(),
                    "Kimi index and state directory disagree.")
    return freeze(project(directory, sid), args)


def configure(parser):
    parser.add_argument("--session-id")
    parser.add_argument("--home", help="Kimi Code data root")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
