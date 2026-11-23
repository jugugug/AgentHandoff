import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_native_clients import SCRIPTS, pipeline
sys.path.insert(0, str(SCRIPTS))
import export_dsh as dsh
import export_kimi as kimi
import export_mimo as mimo
from generator import ExportError

BODY = "  问候🌙\r\n\u2028<&>\t" + "ab雪" * 1024
SID = "session_0123"


def block(value=BODY):
    return {"type": "text", "text": value}


def lines(events):
    return b"".join(json.dumps(e, ensure_ascii=False).encode() + b"\n" for e in events)


def loop(kind, **fields):
    return {"type": "context.append_loop_event", "agentId": "main", "event": dict(type=kind, **fields)}


def kimi_session(home, sid, rounds):
    folder = home / "sessions" / "wd_example" / sid
    wire = folder / "agents/main/wire.jsonl"
    wire.parent.mkdir(parents=True)
    state = {"id": sid, "version": 2, "agents": {"main": {"type": "main"}}}
    (folder / "state.json").write_text(json.dumps(state))
    events = [{"type": "metadata", "protocol_version": "1.5"}]
    for i in range(rounds):
        events += [{"type": "context.append_message", "agentId": "main", "message": {
            "id": f"msg{i}", "role": "user", "origin": {"kind": "user"}, "content": [block()]}},
            loop("step.begin", uuid=f"tool{i}"), loop("tool.call", stepUuid=f"tool{i}"),
            loop("step.end", uuid=f"tool{i}"), loop("tool.result", result={"output": "private"}),
            loop("step.begin", uuid=f"s{i}"), loop("content.part", stepUuid=f"s{i}", part=block()),
            loop("step.end", uuid=f"s{i}"), {"type": "context.apply_compaction", "summary": "private"}]
    wire.write_bytes(lines(events))
    return folder, wire


def dsh_session(path, sid, rounds):
    events = [{"type": "session", "id": sid, "cwd": str(next((p.parent for p in path.parents if p.name == "sessions"), path.parent)), "version": 4, "isSeeded": False, "delegationDepth": 0}]
    for i in range(rounds):
        for tag, role, source, content in [
            ("u", "user", "user", [block()]), ("i", "user", "time-context", [block("private")]),
            ("t", "assistant", "model", [{"type": "tool-call", "name": "private"}]),
            ("a", "assistant", "model", [{"type": "reasoning", "text": "private"}, block()])]:
            msg = {"role": role, "id": tag + str(i), "source": {"kind": source}, "content": content}
            events.append({"type": role + "/message", "surfaceOp": "append",
                           "data": msg if role == "user" else {"message": msg}})
        events += [{"type": "assistant/attempt", "data": {"text": "private"}},
                   {"type": "compaction/summary", "data": {"summary": "private"}}]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(lines(events))
    return events


def mimo_db(path, rounds, version="0.1.17"):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE session(id TEXT PRIMARY KEY,version TEXT,parent_id TEXT,context_from TEXT,
                             revert TEXT,last_checkpoint_message_id TEXT);
        CREATE TABLE session_prefix_snapshot(watermark_message_id TEXT);
        CREATE TABLE message(id TEXT PRIMARY KEY,session_id TEXT,agent_id TEXT,time_created INTEGER,data TEXT);
        CREATE TABLE part(id TEXT PRIMARY KEY,message_id TEXT,session_id TEXT,data TEXT);
        CREATE INDEX parts ON part(message_id,id);
        INSERT INTO session VALUES ('ses_target','0.1.17',NULL,NULL,NULL,'m3'),('ses_other','0.1.17',NULL,NULL,NULL,NULL);
    """)
    db.execute("UPDATE session SET version=? WHERE id='ses_target'", (version,))
    for i in range(rounds):
        for j, (role, parts) in enumerate([
            ("user", [block()]), ("assistant", [{"type": "tool", "text": "private"}]),
            ("assistant", [{"type": "reasoning", "text": "private"}, block()]),
            ("user", [{"type": "checkpoint"}, dict(block("reconstructed"), synthetic=True)]),
            ("user", [block("child")]), ("user", [block("other session")])]):
            mid = f"m{i:04}{j}"
            sid = "ses_other" if j == 5 else "ses_target"
            db.execute("INSERT INTO message VALUES(?,?,?,?,?)",
                       (mid, sid, "child" if j == 4 else "main", i, json.dumps({"role": role})))
            for n, part in enumerate(parts):
                db.execute("INSERT INTO part VALUES(?,?,?,?)", (mid + str(n), mid, sid, json.dumps(part)))
    db.commit()
    db.close()


class Formats(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ)
        self.expected = [("user", [BODY]), ("assistant", [BODY])] * 2

    def test_kimi(self):
        folder, wire = kimi_session(self.root, SID, 2)
        kimi_session(self.root, SID + "other", 1)
        child = folder / "agents/child"
        child.mkdir()
        (child / "wire.jsonl").write_bytes(b"unrelated")
        self.env.update(KIMI_CODE_HOME=str(self.root), KIMI_CODE_SESSION_ID=SID)
        original = wire.read_bytes()
        pipeline(self.root, self.env, "kimi", [], self.expected)
        self.assertEqual(wire.read_bytes(), original)
        for tail in (lines([loop("step.begin", uuid="unfinished")]), b"{", lines([{"type": "context.undo"}])):
            wire.write_bytes(original + tail)
            with self.assertRaises(ExportError):
                kimi.project(folder, SID)
        wire.write_bytes(original)
        state = folder / "state.json"
        state.write_text(json.dumps(dict(json.loads(state.read_bytes()), forkedFrom="parent")))
        with self.assertRaises(ExportError):
            kimi.project(folder, SID)
        with self.assertRaises(ExportError):
            kimi.project(folder, SID + "wrong")

    def test_kimi_turn_replay(self):
        folder, wire = kimi_session(self.root, SID, 0)
        header = wire.read_bytes()

        def turn(tid, answer):
            mid = f"p{tid}"
            return [{"type": "turn.prompt", "turnId": tid, "trigger": "normal", "promptId": mid},
                    {"type": "context.append_message", "message": {"id": mid, "role": "user",
                     "origin": {"kind": "user"}, "content": [block("repeat")]}},
                    loop("step.begin", uuid="tool"), loop("tool.call", stepUuid="tool"),
                    loop("step.end", uuid="tool"), loop("tool.result", result={"output": "private"}),
                    loop("step.begin", uuid=mid), loop("content.part", stepUuid=mid, part=block(answer)),
                    loop("step.end", uuid=mid), {"type": "turn.ended", "turnId": tid}]

        undo = {"type": "context.undo", "count": 2}
        notice = {"type": "context.undone"}
        keep = turn(0, "keep")
        base = keep + turn(1, "old") + turn(2, "older")
        switch = {"type": "agent.switched", "reason": "undo", "agentId": "main", "branch": "b1",
                  "base": {"branch": "main", "line": len(keep) + 1}, "turns": 2, "legacyUndoLine": len(base) + 3}
        active = turn(5, "partial")[:-2]
        for edge in ([], [switch]):
            for tail in ([], active, active[:2], active[:6]):
                events = base + edge + [undo, notice] + turn(3, "discard") + [
                    dict(undo, count=1), notice] + turn(4, "new") + tail
                original = header + lines(events)
                wire.write_bytes(original)
                pipeline(self.root, self.env, "kimi", ["--home", self.root, "--session-id", SID],
                         [("user", ["repeat"]), ("assistant", ["keep"]), ("user", ["repeat"]), ("assistant", ["new"])])
                result = kimi.project(folder, SID)
                self.assertEqual(result["excluded"]["undoneVisibleMessages"], 6)
                self.assertEqual(result["excluded"].get("activeTurnWireLines", 0), len(tail))
                self.assertEqual(result["sourceTurnCount"], len(events) + 1)
                self.assertEqual(wire.read_bytes(), original)
        prompt, user, *steps = turn(1, "discard")
        injection = {"type": "context.append_message", "message": {"role": "user", "content": [block("private")],
                     "origin": {"kind": "injection", "ownerPromptId": "p1"}}}
        retained = [("user", ["repeat"]), ("assistant", ["keep"])]
        for prelude, physical_offset in (([user], 0), ([user, injection], 1), ([injection, user], 0)):
            previous = keep + prelude + [prompt] + steps
            edge = dict(switch, turns=1, legacyUndoLine=len(previous) + 3,
                        base={"branch": "main", "line": len(keep) + 1 + physical_offset})
            for events, expected in ((previous + [edge, dict(undo, count=1), notice] + turn(2, "new"),
                                      retained + [("user", ["repeat"]), ("assistant", ["new"])]),
                                     (keep + prelude + [prompt] + steps[:1], retained)):
                original = header + lines(events)
                wire.write_bytes(original)
                pipeline(self.root, self.env, "kimi", ["--home", self.root, "--session-id", SID], expected)
                if expected == retained:
                    self.assertEqual(kimi.project(folder, SID)["excluded"]["activeTurnFirstWireLine"], len(keep) + 2)
                self.assertEqual(wire.read_bytes(), original)
        for tail in ([user], [user, dict(prompt, promptId="wrong")], [user, user, prompt],
                     [injection, prompt, steps[-1]], [user, injection, prompt, user],
                     [user, {"type": "context.apply_compaction"}, prompt]):
            wire.write_bytes(header + lines(keep + tail))
            with self.assertRaises(ExportError):
                kimi.project(folder, SID)
        # Appending the real end changes the next capture, never the prior frozen bytes.
        original = header + lines(keep + active)
        wire.write_bytes(original)
        prefix = kimi.project(folder, SID)
        with wire.open("ab") as stream:
            stream.write(lines(turn(5, "partial")[-2:]))
        self.assertEqual(len(prefix["turns"]), 2)
        self.assertEqual(len(kimi.project(folder, SID)["turns"]), 4)
        wire.write_bytes(header + lines(keep + [{"type": "context.apply_compaction"}] +
                                       turn(1, "discard") + [dict(undo, count=1)]))
        self.assertEqual(len(kimi.project(folder, SID)["turns"]), 2)
        for tail in ([notice], [dict(undo, count=4)], [switch], [switch, undo],
                     [undo, dict(notice, turns=1)], [{"type": "context.apply_compaction"}, undo],
                     active + turn(5, "overlap"), active + [{"type": "context.clear"}]):
            wire.write_bytes(header + lines(base + tail))
            with self.assertRaises(ExportError):
                kimi.project(folder, SID)
        wire.write_bytes(header + lines(base + active) + b"{")
        with self.assertRaises(ExportError):
            kimi.project(folder, SID)

    def test_mimo(self):
        path = self.root / "data/mimocode.db"
        mimo_db(path, 2)
        self.env["MIMOCODE_HOME"] = str(self.root)
        self.env.pop("MIMOCODE_DB", None)
        original = path.read_bytes()
        pipeline(self.root, self.env, "mimo", ["--session-id", "ses_target"], self.expected)
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ExportError):
            mimo.project(path, "ses_missing")
        db = sqlite3.connect(path)
        db.execute("UPDATE session SET context_from='ses_other'")
        db.commit()
        with self.assertRaises(ExportError):
            mimo.project(path, "ses_target")
        db.execute("UPDATE session SET context_from=NULL")
        db.execute("UPDATE part SET data='{}'")
        db.commit()
        db.close()
        with self.assertRaises(KeyError):
            mimo.project(path, "ses_target")

    def test_mimo_desktop(self):
        path = self.root / "mimocode.db"
        version = "desktop-75e1ed0"
        mimo_db(path, 2, version)
        original = path.read_bytes()
        pipeline(self.root, self.env, "mimo", ["--session-id", "ses_target", "--database", path], self.expected)
        source, = self.root.glob("*.source.json")
        manifest, = self.root.glob("*/references/integrity.json")
        self.assertEqual(json.loads(source.read_bytes())["server"], version)
        self.assertEqual(json.loads(manifest.read_bytes())["server"], version)
        self.assertEqual(path.read_bytes(), original)

    def test_mimo_reject_versions(self):
        for version in ("9.9.9", "desktop-invalid", "desktop-", "unknown", "desktop-123abc", "desktop-" + "a" * 41):
            with self.subTest(version=version):
                path = self.root / version / "mimocode.db"
                mimo_db(path, 1, version)
                dest = path.parent / "out"
                result = subprocess.run([sys.executable, SCRIPTS / "export_mimo.py", "capture",
                                         "--session-id", "ses_target", "--database", path,
                                         "--output-dir", dest, "--work-dir", dest], capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"Unsupported MiMo session version.", result.stderr)
                self.assertFalse(dest.exists())

    def test_dsh(self):
        path = self.root / "sessions/project" / SID / "session.v4.jsonl"
        events = dsh_session(path, SID, 2)
        dsh_session(path.parents[1] / "other/session.v4.jsonl", "other", 1)
        self.env.update(DSH_HOME=str(self.root), DSH_SESSION_ID=SID)
        original = path.read_bytes()
        pipeline(self.root, self.env, "dsh", [], self.expected)
        self.assertEqual(original, path.read_bytes())
        for changes in ({"version": 3}, {"origin": "subagent"}, {"parentSession": "parent"}, {"id": "wrong"}):
            path.write_bytes(lines([dict(events[0], **changes), *events[1:]]))
            with self.assertRaises(ExportError):
                dsh.project(path, SID)
        for tail in (b"{", lines([{"type": "future/required"}]),
                     lines([{"type": "system/message", "surfaceOp": {"op": "replace"}}])):
            path.write_bytes(original + tail)
            with self.assertRaises(ExportError):
                dsh.project(path, SID)

    def test_zstd_frames(self):
        path = self.root / "session.v4.jsonl"
        events = dsh_session(path, SID, 2)
        try:
            from compression import zstd
        except ImportError:
            try:
                from backports import zstd
            except ImportError:
                self.skipTest("Requires Python 3.14+ or backports.zstd")
        compressed = path.with_suffix(".jsonl.zstd")
        data = b"".join(zstd.compress(lines(chunk)) for chunk in (events[:3], events[3:]))
        compressed.write_bytes(data)
        pipeline(self.root, self.env, "dsh", ["--session-id", SID, "--file", compressed], self.expected)
        compressed.write_bytes(data[:-3])
        with self.assertRaises(ExportError):
            dsh.project(compressed, SID)

    def test_ambiguity_and_foreign_workspace(self):
        from argparse import Namespace
        folder, _ = kimi_session(self.root, SID, 1)
        opts = Namespace(session_id=SID, home=str(self.root))
        index = self.root / "session_index.jsonl"
        index.write_bytes(lines([{"sessionId": SID, "deleted": True}]))
        with self.assertRaisesRegex(ExportError, "deletion"):
            kimi.capture(opts)
        (self.root / "sessions" / "other" / SID).mkdir(parents=True)
        (self.root / "sessions" / "other" / SID / "state.json").write_bytes((folder / "state.json").read_bytes())
        with self.assertRaisesRegex(ExportError, "ambiguous"):
            kimi.capture(opts)
        root = self.root / "logs"
        for project in ("first", "second"):
            path = root / project / SID / "session.v4.jsonl"
            dsh_session(path, SID, 1)
        opts = Namespace(session_id=SID, sessions_dir=root, file=None, workspace=None)
        with self.assertRaisesRegex(ExportError, "ambiguous"):
            dsh.capture(opts)
        with self.assertRaisesRegex(ExportError, "workspace mismatch"):
            dsh.project(path, SID, self.root / "unrelated")
        opts.session_id = "missing"
        with self.assertRaisesRegex(ExportError, "Missing"):
            dsh.capture(opts)

    def test_long_history(self):
        n = 160
        folder, _ = kimi_session(self.root, SID, n)
        database = self.root / "mimo.db"
        mimo_db(database, n)
        log = self.root / "session.v4.jsonl"
        dsh_session(log, SID, n)
        for result in (kimi.project(folder, SID), mimo.project(database, "ses_target"), dsh.project(log, SID)):
            messages = [t["messages"][0] for t in result["turns"]]
            self.assertEqual([m["role"] for m in messages], ["user", "assistant"] * n)
            self.assertTrue(all(m["parts"][0]["text"] == BODY for m in messages))

    @unittest.skipUnless(os.getenv("AGENTHANDOFF_TEST_DSH_LOG"), "Set AGENTHANDOFF_TEST_DSH_LOG")
    def test_official_dsh_web_snapshot(self):
        path = Path(os.environ["AGENTHANDOFF_TEST_DSH_LOG"])
        human = "Use the bash tool to run exactly: echo WEB_E2E_OK. Then reply with the single word DONE and stop."
        pipeline(self.root, self.env, "dsh", ["--session-id", "{{session:1}}", "--file", path],
                 [("user", [human]), ("assistant", ["DONE"])])

    @unittest.skipUnless(os.getenv("AGENTHANDOFF_TEST_KIMI_STATE"), "Set AGENTHANDOFF_TEST_KIMI_STATE")
    def test_released_kimi_wire(self):
        state = Path(os.environ["AGENTHANDOFF_TEST_KIMI_STATE"])
        result = kimi.project(state.parent, json.loads(state.read_bytes())["id"])
        self.assertEqual([(m["role"], m["parts"][0]["text"]) for t in result["turns"] for m in t["messages"]],
                         [("user", "Remember this greeting."), ("assistant", "Hello from the released writer.")])
