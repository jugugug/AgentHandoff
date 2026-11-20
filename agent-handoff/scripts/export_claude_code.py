"""Capture the main session messages exposed by the local Claude Agent SDK."""
from collections import Counter
import sys
from uuid import UUID

from generator import ExportError, freeze, require, run_cli
from snapshot import message_record, snapshot, text_part


def project(messages, session_id, sdk_version):
    records, excluded = [], Counter()
    for position, message in enumerate(messages, 1):
        require(message.session_id == session_id, "SDK returned a different session ID.")
        if message.parent_tool_use_id is not None or getattr(message, "parent_agent_id", None) is not None:
            excluded["subagentMessage"] += 1
            continue
        raw, role = message.message, message.type
        require(role in ("user", "assistant") and raw["role"] == role, "Unknown or conflicting Claude role.")
        content = raw["content"]
        if isinstance(content, str):
            parts = [text_part(1, content)]
        else:
            require(isinstance(content, list), "Claude content must be a string or array.")
            parts = []
            for number, block in enumerate(content, 1):
                kind = block["type"]
                if kind == "text":
                    parts.append(text_part(number, block["text"]))
                else:
                    require(kind in {"tool_result", "tool_use", "thinking", "redacted_thinking",
                                     "image", "document", "server_tool_use", "tool_reference"},
                            f"Unknown Claude content block: {kind}")
                    excluded[kind] += 1
        if parts:
            records.append(message_record(position, message.uuid, role, parts))
    return snapshot("Claude Agent SDK get_session_messages (main session)", session_id,
                    sdk_version, len(messages), excluded, records)


def capture(args):
    session_id = str(UUID(args.session_id))
    try:
        from claude_agent_sdk import __version__, get_session_messages
    except ImportError:
        raise ExportError("Claude capture requires claude-agent-sdk with get_session_messages.") from None
    messages = get_session_messages(session_id, directory=args.directory)
    return freeze(project(messages, session_id, __version__), args)


def configure(command):
    command.add_argument("--session-id", required=True, help="Current Claude Code session UUID")
    command.add_argument("--directory", required=True, help="Source project directory")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
