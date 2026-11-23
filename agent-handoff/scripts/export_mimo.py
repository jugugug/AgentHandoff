"""Read one MiMo Code root session in a single SQLite read transaction."""
from collections import Counter
from contextlib import closing
import os
import re
from pathlib import Path
import sqlite3
import sys

from generator import ExportError, freeze, require, run_cli
from native_log import decode_json, add_record
from snapshot import snapshot

NON_TEXT = set("checkpoint compaction tool step-start step-finish syntheticOrIgnored reasoning file agent retry snapshot patch subtask".split())


def default_db():
    home = os.environ.get("MIMOCODE_HOME")
    require(not home or Path(home).is_absolute(), "MIMOCODE_HOME must be absolute.")
    data = Path(home) / "data" if home else Path(os.environ.get("XDG_DATA_HOME") or
                                                 Path.home() / ".local/share") / "mimocode"
    return data / (os.environ.get("MIMOCODE_DB") or "mimocode.db")


def project(path, sid):
    records, excluded = [], Counter()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        db.execute("SELECT watermark_message_id FROM session_prefix_snapshot LIMIT 0")
        row = db.execute("SELECT version,parent_id,context_from,revert,last_checkpoint_message_id "
                         "FROM session WHERE id=?", (sid,)).fetchone()
        require(row, "MiMo session not found in the selected database.")
        version, parent, inherited, revert, _ = row
        require(re.fullmatch(r"(?:0\.1\.\d+(?:[-+].*)?|desktop-[0-9a-fA-F]{7,40})", version),
                "Unsupported MiMo session version.")
        require(not any((parent, inherited, revert)), "Inherited or reverted MiMo history is unsupported.")
        count = 0
        for count, (mid, raw) in enumerate(db.execute(
                "SELECT id,data FROM message WHERE session_id=? AND agent_id='main' ORDER BY time_created,id", (sid,)), 1):
            info = decode_json(raw)
            role = info["role"]
            require(role in ("user", "assistant"), "Unknown MiMo message role.")
            if (role == "assistant" and info.get("summary") is True) or info.get("provenance"):
                excluded["internalMessages"] += 1
                continue
            parts = []
            for (raw_part,) in db.execute("SELECT data FROM part WHERE message_id=? AND session_id=? "
                                          "ORDER BY id", (mid, sid)):
                part = decode_json(raw_part)
                if part.get("synthetic") or part.get("ignored"):
                    parts.append({"type": "syntheticOrIgnored"})
                else:
                    parts.append(part)
            add_record(records, count, mid, role, parts, excluded, NON_TEXT)
    return snapshot("MiMo Code", sid, version, count, excluded, records)


def capture(args):
    try:
        return freeze(project(Path(args.database) if args.database else default_db(), args.session_id), args)
    except sqlite3.Error as exc:
        raise ExportError(f"Cannot read compatible MiMo Code database: {exc}") from exc


def configure(parser):
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--database", help="Explicit MiMo Code SQLite database")


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
