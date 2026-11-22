"""Project committed DSH v4 JSONL messages from a root session."""
from collections import Counter
import os
from pathlib import Path
import re
import sys

from generator import require, freeze, run_cli
from native_log import add_record, frozen_bytes, rows, LIMIT
from snapshot import snapshot

# Official session-format catalog v4. Unknown required events invalidate a projection.
KNOWN = set("""action-cards/decision agent-preset/selected agent/inbox/spliced approval/asked
approval/decided approval/policy assistant/attempt assistant/message command/done
command/run compaction/end compaction/prune compaction/start compaction/summary
deliverables/presented developer/message feedback/message-delete
feedback/message-put feedback/record goal/change hook/invoked hook/result
image/offload job/registered job/settled llm/retry llm/retry-started model/selection
permission/preset plan/mode request/context request/header sandbox/mode
schedule/change session-log-deepseek/delivery-accepted session/end-seed
session/title session/title-llm-request step/end step/start subagent/catalog
subagent/descriptor subagent/model-selection-policy system/message team/member
team/message/delivered team/message/queued team/mode team/task todo/write
tool-workflow/agent-end tool-workflow/agent-start tool-workflow/run-end
tool-workflow/run-start tool/call tool/ptc-dispatch tool/ptc-dispatch-start
tool/result turn/end turn/start user/message web/deepseek-search-llm-request
working-directory/change workspace-root/change
workspace/changes""".split())
INTERNAL_SOURCES = set("""action-cards agent-message runtime-context skill-catalog time-context
system-prompt model-selection plan-mode ptc-mode repeat-tool-reminder retry schedule tool-goal
tool-jobs tool-registry working-directory user-approval tmux-context timeline-priority
hooks-claude-code hooks-codex webhook cua-activity cua-held-inputs cua-inputs-released""".split())
SURFACE = {"user/message", "assistant/message", "tool/result", "developer/message", "system/message"}


def project(path, sid, workspace=None):
    data = frozen_bytes(path)
    if path.name.endswith(".zstd"):
        try:
            from compression import zstd
        except ImportError:
            try:
                from backports import zstd
            except ImportError as exc:
                raise ValueError("Zstd requires Python 3.14+ or backports.zstd.") from exc
        # DSH appends independent frames. Check EOF for every frame, including the last.
        decoded = bytearray()
        try:
            frame = zstd.ZstdDecompressor()
            for offset in range(0, len(data), 65536):
                chunk = data[offset:offset + 65536]
                while chunk:
                    if frame.eof:
                        frame = zstd.ZstdDecompressor()
                    decoded.extend(frame.decompress(chunk, LIMIT + 1 - len(decoded)))
                    require(len(decoded) <= LIMIT, "Decoded log exceeds 128 MiB.")
                    chunk = frame.unused_data if frame.eof else b""
            require(frame.eof, "Truncated Zstd frame.")
        except zstd.ZstdError as exc:
            raise ValueError("Invalid Zstd log.") from exc
        data = decoded
    stream = rows(data)
    header = next(stream)
    require(header["type"] == "session" and header["version"] == 4 and header["id"] == sid,
            "Expected exact DSH session ID and format v4.")
    if workspace is not None:
        require(header.get("cwd") and Path(header["cwd"]).resolve() == Path(workspace).resolve(),
                "DSH workspace mismatch. Supply the original --workspace or explicitly select the source file and ID.")
    require(not header.get("parentSession") and not header.get("origin") and
            not header.get("isSeeded") and not header.get("delegationDepth"), "Unsupported fork/seed/child.")
    records, excluded, seen = [], Counter(), set()
    count = 0
    for count, event in enumerate(stream, 1):
        kind = event["type"]
        require(kind in KNOWN or event.get("ignorable") is True, f"Unknown required DSH event: {kind}")
        if kind in SURFACE or "surfaceOp" in event:
            require(event.get("surfaceOp") == "append", "Unsupported DSH surface replacement.")
        if kind not in ("user/message", "assistant/message"):
            excluded[kind] += 1
            continue
        role = kind.split("/")[0]
        msg = event["data"] if role == "user" else event["data"]["message"]
        require(msg["role"] == role, "Conflicting DSH message role.")
        mid = msg["id"]
        require(mid not in seen, "Duplicate DSH message ID.")
        seen.add(mid)
        origin = msg["source"]["kind"]
        if origin != ("user" if role == "user" else "model"):
            require(role == "user" and origin in INTERNAL_SOURCES, f"Unsupported DSH message source: {origin}")
            excluded["internalMessages"] += 1
            continue
        add_record(records, count, mid, role, msg["content"], excluded, {"image", "reasoning", "tool-call"})
    return snapshot("DeepSeek Harness", sid, "JSONL v4", count, excluded, records)


def capture(args):
    sid = args.session_id or os.environ.get("DSH_SESSION_ID")
    require(sid, "Supply the exact DSH session ID.")
    if args.file:
        path = Path(args.file)
    else:
        require(re.fullmatch(r"[\w-]+", sid), "Supply --file for an encoded session ID.")
        root = Path(args.sessions_dir or Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh") / "sessions")
        candidates = list(root.glob("*/" + sid + "/session.v*.jsonl*"))
        for candidate in candidates:
            generation = re.fullmatch(r"session\.v(\d+)\.jsonl(?:\.zstd)?", candidate.name)
            require(not generation or int(generation[1]) <= 4, "A newer DSH generation is present.")
        matches = [p for p in candidates
                   if p.name in ("session.v4.jsonl", "session.v4.jsonl.zstd")]
        require(len(matches) == 1, "Missing or ambiguous v4 JSONL generation. Supply the exact file.")
        path = matches[0]
    workspace = args.workspace
    if not args.session_id and workspace is None:
        workspace = Path.cwd()
    return freeze(project(path, sid, workspace), args)


def configure(parser):
    parser.add_argument("--session-id")
    parser.add_argument("--workspace", help="Expected original session cwd")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--file")
    group.add_argument("--sessions-dir")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
