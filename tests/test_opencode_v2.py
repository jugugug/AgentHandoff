"""Synthetic 2.3.2 transcript records. No Desktop conversation data is stored here."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import export_opencode as oc
from generator import ExportError


SID = "ses_example"
TEXT = "  原文🧭\r\n第二行\n"


def export(*messages):
    return {"info": {"id": SID}, "messages": list(messages)}


def run(script, *args):
    return json.loads(subprocess.check_output([sys.executable, "-X", "utf8", SCRIPTS / script, *args]))


class OpenCode2Tests(unittest.TestCase):
    def test_file_to_verified_skill(self):
        data = export(
            {"type": "system", "id": "s", "text": "internal"},
            {"type": "user", "id": "u", "text": TEXT, "files": [{}], "agents": []},
            {"type": "assistant", "id": "a", "content": [
                {"type": "reasoning", "text": "internal"}, {"type": "text", "text": ""},
                {"type": "tool"}, {"type": "text", "text": TEXT}]},
            {"type": "assistant", "id": "b", "content": [{"type": "text", "text": TEXT}]},
            {"type": "assistant", "id": "c", "content": [{"type": "tool"}]},
            {"type": "idle", "id": "i"},
        )
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / "测试 export.json"
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            src.write_bytes(raw)
            cap = run("export_opencode.py", "capture", "--file", src, "--session-id", SID,
                      "--work-dir", d, "--output-dir", d)
            self.assertEqual(src.read_bytes(), raw)
            root = Path(cap["skillDir"])
            self.assertEqual(cap["excluded"], {"record:system": 1, "record:idle": 1, "user:files": 1,
                             "record:assistant-without-text": 1, "tool": 2, "reasoning": 1})
            manifest = json.loads((root / "references/integrity.json").read_bytes())
            self.assertEqual(manifest["sourceTurnCount"], 6)
            spans = []
            for turn in manifest["turns"]:
                buf = (root / turn["file"]).read_bytes()
                for span in turn["spans"]:
                    start = span["offset"]
                    spans.append((turn["sourcePosition"], span["messageId"], span["role"], span["partPosition"],
                                  buf[start:start + span["length"]].decode("utf-8")))
            self.assertEqual(spans, [(2, "u", "user", 1, TEXT), (3, "a", "assistant", 2, ""),
                                     (3, "a", "assistant", 4, TEXT), (4, "b", "assistant", 1, TEXT)])
            meta = d / "navigation.json"
            meta.write_text(json.dumps({"description": "Continue the two-line text example.",
                "summary": "The user supplied two lines and the assistant repeated them.",
                "questions": [{"file": Path(f).name, "question": q} for f, q in zip(cap["files"],
                              ["What was the input?", "First repetition", "Second repetition"])]}), encoding="utf-8")
            args = ["--skill-dir", root, "--snapshot", cap["snapshot"]]
            run("generator.py", "finalize", *args, "--metadata", meta)
            verified = run("generator.py", "verify", *args)
            self.assertTrue(verified["complete"])
            self.assertEqual(verified["comparison"], "frozen-source-and-bytes")

    def test_reject_ambiguous_or_malformed_records(self):
        for record in (
            {"type": "user", "id": "u"}, {"type": "user", "text": "no id"},
            {"type": "user", "id": "u", "text": "hello", "content": []},
            {"type": "assistant", "id": "a"}, {"type": "unknown", "id": "x"},
            {"type": "assistant", "id": "a", "content": [{"type": "delta", "text": "new"}]},
            {"type": "assistant", "id": "a", "content": [{"type": "text", "text": None}]},
            {"type": "user", "id": "u", "text": "", "sessionID": "ses_other"},
            {"info": {}, "parts": []},
        ):
            with self.subTest(record=record), self.assertRaisesRegex(ExportError, "record 2"):
                oc.project(export({"type": "idle", "id": "i"}, record), SID)
        with self.assertRaisesRegex(ExportError, "different session"):
            oc.project(export({"type": "user", "id": "u", "text": "x"}), "ses_other")

    def test_duplicate_json_keys(self):
        with self.assertRaisesRegex(ExportError, "Duplicate OpenCode JSON field: text"):
            oc.decode_export(b'{"type":"user","text":"first","text":"second"}')

    def test_cli_version_and_raw_stdout(self):
        data = export({"type": "user", "id": "u", "text": TEXT})
        def fake(command, stdout):
            if command == ["exe", "--version"]:
                return subprocess.CompletedProcess(command, 0, b"opencode v2.3.2\r\n")
            self.assertEqual(command, ["exe", "session", "export", SID])
            stdout.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        with patch.object(oc, "run_command", side_effect=fake):
            snap = oc.capture_cli("exe", SID)
        self.assertEqual(snap["turns"][0]["messages"][0]["parts"][0]["text"], TEXT)

    def test_fail_on_bad_cli_output(self):
        for raw in (b'{"info":', b'{"invalid":"\xff"}'):
            def fake(command, stdout):
                if command[-1] == "--version":
                    return subprocess.CompletedProcess(command, 0, b"2.3.2")
                stdout.write(raw)
            with self.subTest(raw=raw), patch.object(oc, "run_command", side_effect=fake), self.assertRaises(ValueError):
                oc.capture_cli("exe", SID)

    def test_new_database_refers_user_to_cli(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "opencode.db"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE session_v2(id)")
            finally:
                db.close()
            with self.assertRaisesRegex(ExportError, "CLI capture"):
                oc.read_database(path, SID)

    @unittest.skipUnless(os.name == "nt", "Windows Desktop lookup")
    def test_desktop_cli_lookup_order(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA": tmp, "PATH": ""}):
            desktop = Path(tmp) / "Programs/ai.opencode.desktop/resources/opencode-cli.exe"
            desktop.parent.mkdir(parents=True)
            desktop.touch()
            self.assertEqual(oc.find_cli(None), desktop)
            path_exe = Path(tmp) / "opencode.exe"
            path_exe.touch()
            with patch.dict(os.environ, {"PATH": tmp}):
                self.assertEqual(oc.find_cli(None), path_exe)
                self.assertEqual(oc.find_cli(str(desktop)), desktop.resolve())
                with self.assertRaises(ExportError):
                    oc.find_cli(str(Path(tmp) / "missing.exe"))
