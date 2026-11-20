"""Run with python -m unittest discover -s tests. Source fixtures contain no private chats."""
from argparse import Namespace
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import export_claude_code as claude
import export_codex_conversation as codex
import export_gemini as gemini
import export_opencode as opencode
import generator as gen


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "会话 with spaces"
        self.root.mkdir()
        self.args = Namespace(output_dir=self.root, work_dir=self.root)

    def finish(self, capture):
        root = Path(capture["skillDir"])
        metadata = self.root / "meta.json"
        metadata.write_bytes(gen.json_bytes({"summary": "Summary", "description": "Test handoff",
            "questions": [{"file": Path(name).name, "question": "What happened to [old](file)?"} for name in capture["files"]]}))
        args = Namespace(skill_dir=root, metadata=metadata, snapshot=capture["snapshot"])
        self.assertTrue(gen.finalize(args)["complete"])
        self.assertEqual(gen.verify(root, args.snapshot)["comparison"], "frozen-source-and-bytes")
        return root

    def test_gemini_cli_and_tamper(self):
        text = "  original\r\n雪🧭\n"
        data = [{"role": "user", "parts": [{"text": text}, {"text": ""}]},
                {"role": "model", "parts": [{"text": "secret", "thought": True}, {"text": text}, {"text": text}]}]
        source = self.root / "chat.json"
        raw = gen.json_bytes(data)
        source.write_bytes(raw)
        cmd = [sys.executable, "-X", "utf8", str(SCRIPTS / "export_gemini.py"), "capture", "--file",
               str(source), "--work-dir", str(self.root), "--output-dir", str(self.root)]
        capture = json.loads(subprocess.check_output(cmd))
        root = self.finish(capture)
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(capture["excluded"], {"thought": 1})
        manifest = gen.read_json(root / "references/integrity.json")
        texts = []
        for turn in manifest["turns"]:
            buf = (root / turn["file"]).read_bytes()
            texts.extend(buf[s["offset"]:s["offset"] + s["length"]].decode() for s in turn["spans"])
        self.assertEqual(texts, [text, "", text, text])
        Path(capture["snapshot"]).write_bytes(b"{}")
        with self.assertRaisesRegex(gen.ExportError, "snapshot changed"):
            gen.verify(root, capture["snapshot"])
        (root / capture["files"][0]).write_bytes(b"edited")
        with self.assertRaisesRegex(gen.ExportError, "file changed"):
            gen.verify(root)

    def test_codex_legacy_bytes(self):
        items = [{"type": "userMessage", "id": "m", "content": [{"type": "image"},
                  {"type": "text", "text": ""}, {"type": "text", "text": "x\r\n"}]},
                 {"type": "reasoning"}, {"type": "agentMessage", "phase": "commentary", "id": "a", "text": "x"}]
        thread = {"id": "tid", "turns": [{"id": "turn", "items": items}]}
        capture = gen.freeze(codex.project_thread(thread, "fixture"), self.args)
        root = self.finish(capture)
        expected = b"# Turn 001\n\n## User\n\n\n\n<!-- User text part 3 -->\n\nx\r\n\n\n## Assistant\n\nx\n"
        self.assertEqual((root / capture["files"][0]).read_bytes(), expected)
        self.assertEqual(capture["excluded"], {"userContent:image": 1, "reasoning": 1})
        with patch.dict(os.environ, {"CODEX_THREAD_ID": ""}), self.assertRaisesRegex(gen.ExportError, "missing"):
            codex.read_thread("codex", 1)
        items.append({"type": "unknown"})
        with self.assertRaises(gen.ExportError):
            codex.project_thread(thread, "fixture")

    def test_long_capture_and_index(self):
        data = [{"role": "user", "parts": [{"text": str(i)}]} for i in range(1050)]
        projected = gemini.project(gen.json_bytes(data))
        files, spans = gen.render(projected)
        self.assertEqual([entry["sourcePosition"] for entry in spans], list(range(1, 1051)))
        self.assertTrue(files["references/conversation/1050.md"].endswith(b"1049\n"))
        capture = gen.freeze(gemini.project(gen.json_bytes(data[:2])), self.args)
        root = self.finish(capture)
        (root / "references/index.md").write_bytes(b"[one](conversation/001.md)")
        with self.assertRaisesRegex(gen.ExportError, "every Conversation"):
            gen.verify(root)

    def test_reject_bad_inputs(self):
        for data in ([], {}, [{"role": "system", "parts": []}], [{"role": "model", "parts": [{"new": "x"}]}],
                     [{"role": "user", "parts": [{"text": None}]}]):
            with self.subTest(data=data), self.assertRaises(gen.ExportError):
                gemini.project(gen.json_bytes(data))
        with self.assertRaises(FileNotFoundError):
            gemini.capture(Namespace(file=self.root / "missing"))
        with self.assertRaises(ValueError):
            gemini.project(b"[truncated")
        with self.assertRaisesRegex(gen.ExportError, "Cannot read"):
            opencode.read_database(self.root / "missing-db", "ses_x")
        self.assertFalse((self.root / "missing-db").exists())

    def test_opencode_ownership_and_exclusions(self):
        part = {"sessionID": "ses_x", "messageID": "m", "type": "text", "text": "ok"}
        msg = {"info": {"id": "m", "sessionID": "ses_x", "role": "user"},
               "parts": [dict(part, type="file"), part]}
        data = {"info": {"id": "ses_x"}, "messages": [msg]}
        source = opencode.project(data, "ses_x")
        self.assertEqual(source["excluded"], {"file": 1})
        self.finish(gen.freeze(source, self.args))
        for key, value in (("sessionID", "other"), ("messageID", "other"), ("type", "unknown")):
            with self.subTest(key=key), patch.dict(part, {key: value}), self.assertRaises(gen.ExportError):
                opencode.project(data, "ses_x")
        with self.assertRaises(gen.ExportError):
            opencode.project(data, "ses_y")

    def test_database_ambiguous_order_and_revert(self):
        path = self.root / "opencode.db"
        db = sqlite3.connect(path)
        try:
            db.executescript("""
                CREATE TABLE session(id TEXT, version TEXT, revert TEXT);
                CREATE TABLE message(id TEXT, session_id TEXT, time_created INTEGER, data TEXT);
                CREATE TABLE part(message_id TEXT, session_id TEXT, id TEXT, data TEXT);
                INSERT INTO session VALUES ('ses_x','1.2.0',NULL);
                INSERT INTO message VALUES ('a','ses_x',7,'{"role":"user"}');
                INSERT INTO message VALUES ('b','ses_x',7,'{"role":"assistant"}');
            """)
            db.commit()
            with self.assertRaisesRegex(gen.ExportError, "Ambiguous"):
                opencode.read_database(path, "ses_x")
            db.execute("UPDATE message SET time_created=8 WHERE id='b'")
            db.execute("UPDATE session SET revert=?", (json.dumps({"messageID": "b"}),))
            db.commit()
            with self.assertRaisesRegex(gen.ExportError, "revert"):
                opencode.project(opencode.read_database(path, "ses_x"), "ses_x")
        finally:
            db.close()

    def test_claude_blocks(self):
        msg = SimpleNamespace(type="assistant", uuid="m", session_id="s", parent_tool_use_id=None,
            message={"role": "assistant", "content": [{"type": "thinking"}, {"type": "text", "text": ""}]})
        child = SimpleNamespace(session_id="s", parent_tool_use_id="tool")
        snap = claude.project([child, msg], "s", "fixture")
        self.assertEqual(snap["excluded"], {"subagentMessage": 1, "thinking": 1})
        self.finish(gen.freeze(snap, self.args))
        msg.message["content"].append({"type": "new"})
        with self.assertRaises(gen.ExportError):
            claude.project([msg], "s", "fixture")

    def test_claude_sdk_local_session(self):
        try:
            from claude_agent_sdk._internal.sessions import _sanitize_path
        except ImportError:
            self.skipTest("Install claude-agent-sdk to exercise the official local reader")
        sid = str(uuid.uuid4())
        project = str(Path(__file__).resolve().parent)
        folder = self.root / "projects" / _sanitize_path(project)
        folder.mkdir(parents=True)
        records = []
        parent = None
        for role, value in (("user", "test\r\n雪"), ("assistant", "response")):
            mid = str(uuid.uuid4())
            records.append({"type": role, "uuid": mid, "parentUuid": parent, "sessionId": sid,
                            "message": {"role": role, "content": [{"type": "text", "text": value}]}})
            parent = mid
        path = folder / (sid + ".jsonl")
        raw = b"".join(json.dumps(record).encode() + b"\n" for record in records)
        path.write_bytes(raw)
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root)}):
            capture = claude.capture(Namespace(**vars(self.args), session_id=sid, directory=project))
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual((capture["userMessages"], capture["assistantMessages"]), (1, 1))
        self.finish(capture)


if __name__ == "__main__":
    unittest.main()
