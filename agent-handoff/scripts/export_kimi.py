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
    # Each ordinary prompt records the output length BEFORE its whole turn.
    anchors = []
    pending_owner = None
    unframed_loop = False
    pending_user = False
    trailing_injection = None
    user_seen = False
    active = None
    ended = None
    clean_boundary = True
    branch = "main"
    branches = {branch}
    switch = None
    confirmation = None
    step = None
    blocks = []
    count = 1
    for count, row in enumerate(stream, 2):
        kind = row["type"]
        require(row.get("agentId", "main") == "main" or not kind.startswith("context."),
                "Foreign agent context in main wire.")
        if pending_owner is not None and (kind.startswith(("context.", "turn.", "agent.")) and
                                          kind not in ("context.append_message", "turn.prompt")):
            # Older unframed wires start directly with a user message and a loop step.
            require(ended is None and kind == "context.append_loop_event" and
                    row["event"]["type"] == "step.begin" and pending_user, "Unclaimed Kimi prompt messages.")
            pending_owner = None
        if switch is not None:
            require(kind == "context.undo", "Missing undo after branch switch.")
        if confirmation is not None and kind != "context.undone":
            require(not confirmation[2], "Incomplete undo switch triple.")
            confirmation = None
        if kind == "turn.prompt":
            require(not unframed_loop, "Unframed Kimi loop before numbered prompt.")
            require(active is None and step is None, "Overlapping Kimi turns.")
            tid = row.get("turnId")
            require(type(tid) is int and tid >= 0, "Unsupported implicit turn ID.")
            ordinary = (row.get("origin", {}).get("kind", "user") == "user" and
                        row.get("trigger", "normal") == "normal" and bool(row.get("promptId")))
            prompt_id = row.get("promptId")
            user_seen = pending_owner is not None and pending_user
            start, before = count, len(records)
            wire_start = count
            if pending_owner is not None:
                owner, start, before = pending_owner
                require(ordinary and owner == prompt_id, "Pre-prompt message ownership mismatch.")
                wire_start = trailing_injection or start
                pending_owner = None
            active = (tid, start, before, branch, wire_start)
            if clean_boundary and ordinary:
                anchors.append(active)
            else:
                anchors.clear()
            clean_boundary = clean_boundary and ordinary
        elif kind == "turn.ended":
            require(active and row.get("turnId") == active[0] and step is None, "Unmatched Kimi turn end.")
            require(not clean_boundary or user_seen, "Completed prompt has no matching user message.")
            ended = count
            active = None
            clean_boundary = True
        elif kind in ("turn.steer", "turn.cancel"):
            raise ValueError("Steered or cancelled Kimi timelines require separate replay.")
        elif kind == "agent.switched":
            require(row.get("reason") == "undo" and row.get("agentId") == "main" and
                    row.get("legacyUndoLine") == count + 1 and isinstance(row.get("branch"), str)
                    and row["branch"] not in branches, "Unsupported Kimi branch switch.")
            switch = row
        elif kind == "context.undo":
            n = row.get("count")
            require(type(n) is int and 0 < n <= len(anchors) and active is None and step is None
                    and clean_boundary, "Undo exceeds verified completed turns or compaction boundary.")
            tid, _, before, owner, wire_start = anchors[-n]
            if switch is not None:
                require(switch["turns"] == n and switch["base"] == {"branch": owner, "line": wire_start - 1},
                        "Undo branch base disagrees with prompt anchor.")
                branch = switch["branch"]
                branches.add(branch)
            confirmation = (n, tid, switch is not None)
            switch = None
            excluded["undoneVisibleMessages"] += len(records) - before
            excluded[kind] += 1
            del records[before:]
            del anchors[-n:]
            ended = count
        elif kind == "context.undone":
            require(confirmation and row.get("turns", confirmation[0]) == confirmation[0] and
                    row.get("fromTurnId", confirmation[1]) == confirmation[1], "Conflicting undo notification.")
            confirmation = None
            excluded[kind] += 1
        elif kind == "context.append_message":
            msg = row["message"]
            origin = msg.get("origin", {})
            human = msg["role"] == "user" and origin.get("kind") == "user"
            owner = origin.get("ownerPromptId") if origin.get("kind") == "injection" else None
            if human:
                owner = msg.get("id")
            if active is None:
                if owner is not None:
                    require(isinstance(owner, str) and owner and step is None, "Invalid pre-prompt owner.")
                    if pending_owner is None:
                        pending_owner = (owner, count, len(records))
                        pending_user = False
                        trailing_injection = None
                    require(owner == pending_owner[0] and not (human and pending_user),
                            "Conflicting pre-prompt messages.")
                    # Upstream stops its backward scan before a user preceding owned injections.
                    # Verify that physical edge separately from the visible turn start.
                    if pending_user and not human and trailing_injection is None:
                        trailing_injection = count
                    pending_user |= human
                else:
                    require(pending_owner is None, "Unowned message inside Kimi prompt prelude.")
                    clean_boundary = False
                    anchors.clear()
            elif clean_boundary and owner is not None:
                require(owner == prompt_id, "Prompt and message owner disagree.")
            if msg["role"] == "user" and msg["origin"]["kind"] == "user":
                if active and clean_boundary:
                    require(not user_seen and msg.get("id") == prompt_id, "Prompt and user message IDs disagree.")
                    user_seen = True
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
            if active is None:
                unframed_loop = True
                clean_boundary = False
                anchors.clear()
            event = row["event"]
            if active and "turnId" in event:
                require(str(event["turnId"]) == str(active[0]), "Loop event belongs to a different turn.")
            op = event["type"]
            if op == "step.begin":
                require(not active or not clean_boundary or user_seen, "Kimi step precedes its user message.")
                require(step is None and event["uuid"], "Overlapping steps.")
                step, blocks = event["uuid"], []
            elif op == "content.part":
                require(step is not None and step == event["stepUuid"], "Detached content part.")
                part = event["part"]
                require(part["type"] in NON_TEXT or (part["type"] == "text" and isinstance(part["text"], str)),
                        "Unsupported Kimi content part.")
                blocks.append(part)
            elif op == "step.end":
                require(step is not None and step == event["uuid"], "Mismatched step end.")
                add_record(records, count, step, "assistant", blocks, excluded, NON_TEXT)
                step = None
            else:
                require(op in ("tool.call", "tool.result"), f"Unsupported Kimi loop event: {op}")
                if op == "tool.call":
                    require(step is not None and step == event["stepUuid"], "Detached Kimi tool call.")
                excluded[op] += 1
        else:
            if kind == "context.apply_compaction":
                anchors.clear()
            require(kind != "metadata" and (not kind.startswith("context.") or
                    kind == "context.apply_compaction"), f"Unsupported Kimi history change: {kind}")
            excluded[kind] += 1
    require(pending_owner is None, "Incomplete Kimi prompt prelude.")
    require(switch is None and not (confirmation and confirmation[2]), "Incomplete undo switch triple.")
    if active is not None:
        require(ended and clean_boundary and anchors and anchors[-1] == active,
                "Cannot prove the completed Kimi history prefix.")
        excluded["activeTurnFirstWireLine"] = active[1]
        excluded["completedPrefixThroughWireLine"] = active[1] - 1
        excluded["activeTurnWireLines"] = count - active[1] + 1
        del records[active[2]:]
    else:
        require(step is None and (ended is None or clean_boundary), "Incomplete or detached Kimi turn.")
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
