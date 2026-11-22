"""Gemini 0.70.0 recorder examples. Optional client test uses a local model-response fixture."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import export_gemini as gemini
from generator import ExportError

SID = "e717ea23-67b9-436f-b8cf-0f86cc73df58"
HEADER = {"sessionId": SID, "projectHash": "test-project", "kind": "main"}
TEXT = "  两行🧭\r\n二\u2028\n"


def msg(mid, kind, content, **fields):
    return dict(id=mid, timestamp="2026-11-22T00:00:00Z", type=kind, content=content, **fields)


def encode(*records):
    return b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in records)


def texts(projected):
    return [(m["id"], m["role"], [(p["position"], p["text"]) for p in m["parts"]])
            for turn in projected["turns"] for m in turn["messages"]]


def run(script, *args, env=None):
    return json.loads(subprocess.check_output([sys.executable, "-X", "utf8", SCRIPTS / script, *args], env=env))


class NativeTests(unittest.TestCase):
    def test_native_roles_and_exclusions(self):
        data = encode(HEADER,
            msg("u", "user", [TEXT, {"text": ""}, {"text": "<hook_context>internal</hook_context>"}],
                displayContent="presentation"),
            msg("t", "user", [{"functionResponse": {"response": {"text": "secret"}}}, {"text": "side output"}]),
            msg("a", "gemini", [{"text": "reason", "thought": True}, {"functionCall": {}}, {"text": TEXT},
                               {"text": TEXT}], toolCalls=[{"id": "call", "result": [{}]}], thoughts=[{}]),
            msg("i", "info", "status"), msg("e", "error", "failure"), msg("w", "warning", "warning"))
        result = gemini.project_native(data, SID)
        self.assertEqual(texts(result), [("u", "user", [(1, TEXT), (2, "")]),
                         ("a", "assistant", [(3, TEXT), (4, TEXT)])])
        self.assertEqual(result["sourceTurnCount"], 6)
        self.assertEqual(result["excluded"], dict(displayContent=1, hook_context=1, toolResponseTurn=1,
            toolResponseText=1, functionResponse=1, functionCall=1, thought=1, toolCalls=1, toolResults=1,
            thoughts=1, **{"record:info": 1, "record:error": 1, "record:warning": 1}))

    def test_resume_rewind_revisions_and_order(self):
        data = encode(HEADER, msg("x", "user", "before checkpoint"),
            {"$set": {"messages": [msg("u", "user", "draft"), msg("a", "gemini", "old"),
                                  msg("r", "user", "fork"), msg("s", "gemini", "subsequent")]}},
            {"$rewindTo": "r"}, msg("u", "user", TEXT), msg("b", "gemini", TEXT),
            msg("rem", "warning", "remove"), {"$set": {"sessionId": SID, "summary": "source summary"}},
            {"$patch": {"updates": [{"id": "a", "content": ""}], "removeIds": ["rem"], "orderIds": ["b", "a"]}})
        self.assertEqual(texts(gemini.project_native(data)), [
            ("u", "user", [(1, TEXT)]), ("b", "assistant", [(1, TEXT)]), ("a", "assistant", [(1, "")])])

    def test_tool_result_update_preserves_role_text(self):
        data = encode(HEADER, msg("a", "gemini", "", toolCalls=[{"id": "c"}]),
                      {"$patch": {"id": "a", "content": {"text": TEXT},
                                  "toolCalls": [{"id": "c", "result": [{"text": "private tool output"}]}]}})
        result = gemini.project_native(data)
        self.assertEqual(texts(result), [("a", "assistant", [(1, TEXT)])])
        self.assertEqual(result["excluded"], {"log:patch": 1, "toolCalls": 1, "toolResults": 1})

    def test_bad_records_stop_capture(self):
        for record in ({"$unknown": []}, msg("new", "developer", "x"), {"id": "x", "type": "user"},
                       {"$set": {"sessionId": "other"}}, {"$rewindTo": "other"},
                       {"$set": {"kind": "subagent"}}, {"$patch": {"updates": [{"id": "missing", "content": "x"}]}},
                       {"$patch": {"newField": True}}, msg("z", "gemini", [{"unrecognised": "x"}])):
            with self.subTest(record=record), self.assertRaises(ExportError):
                gemini.project_native(encode(HEADER, msg("u", "user", TEXT), record))
        for bad in (b"{broken}\n", b'{"type":"user","id":"u","content":"a","content":"b"}\n', b"\xff\n"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ExportError, "line 2"):
                gemini.project_native(encode(HEADER) + bad)
        with self.assertRaisesRegex(ExportError, "differs"):
            gemini.project_native(encode(HEADER), "other")

    def test_selection_by_header_and_ambiguity(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"GEMINI_CLI_HOME": tmp, "SANDBOX": ""}):
            chats = Path(tmp) / ".gemini/tmp/project/chats"
            chats.mkdir(parents=True)
            selected = chats / ("session-sample-" + SID[:8] + ".jsonl")
            selected.write_bytes(encode(HEADER))
            newer = selected.with_name("session-other-" + SID[:8] + ".jsonl")
            newer.write_bytes(encode(dict(HEADER, sessionId=SID[:-1] + "0")))
            self.assertEqual(gemini.locate(SID), selected)
            with self.assertRaises(ExportError):
                gemini.locate(SID[:8])
            newer.write_bytes(encode(HEADER))
            with self.assertRaisesRegex(ExportError, "Found 2"):
                gemini.locate(SID)
            with self.assertRaisesRegex(ExportError, "Found 0"):
                gemini.locate("deadbeef-0000-0000-0000-000000000000")

    def test_snapshot_append_and_changed_prefix(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "active.jsonl"
            raw = encode(HEADER, msg("u", "user", TEXT))
            path.write_bytes(raw)
            fstat = os.fstat

            def append_after_stat(fd):
                stat = fstat(fd)
                with path.open("ab") as out:
                    out.write(b'{"unfinished":')
                return stat

            with patch("gemini_jsonl.os.fstat", side_effect=append_after_stat):
                self.assertEqual(gemini.frozen_prefix(path), raw)
            with self.assertRaisesRegex(ExportError, "Incomplete"):
                gemini.frozen_prefix(path)
            path.write_bytes(raw)
            with path.open("rb", buffering=0) as stream:
                reader = Mock(wraps=stream)

                def overwrite_then_seek(offset):
                    with open(path, "wb") as out:
                        out.write(raw.replace(b"main", b"edit"))
                    stream.seek(offset)

                reader.seek.side_effect = overwrite_then_seek
                with patch.object(Path, "open", return_value=nullcontext(reader)), self.assertRaisesRegex(ExportError, "changed"):
                    gemini.frozen_prefix(path)

    def test_jsonl_capture_to_skill(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            log = d / "导出.jsonl"
            log.write_bytes(encode(HEADER, msg("u", "user", "Which city is the capital of France?"),
                                   msg("a", "gemini", "Paris.")))
            cap = run("export_gemini.py", "capture", "--jsonl", log, "--output-dir", d, "--work-dir", d)
            self.assertEqual(len(cap["files"]), 2)
            check_skill(self, d, cap)

    @unittest.skipUnless(os.environ.get("AGENTHANDOFF_TEST_GEMINI_JS"), "Set path to Gemini CLI 0.70.0 bundle/gemini.js")
    def test_real_cli_with_local_response(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            project = d / "project"
            project.mkdir()
            settings = d / ".gemini/settings.json"
            settings.parent.mkdir()
            settings.write_text(json.dumps({"security": {"auth": {"selectedType": "gemini-api-key"}},
                "privacy": {"usageStatisticsEnabled": False}, "telemetry": {"enabled": False}}), encoding="utf8")
            prompt = "Which city is the capital of France?"
            response = {"candidates": [{"content": {"parts": [{"text": "Paris."}], "role": "model"},
                                        "finishReason": "STOP", "index": 0}]}
            tape = d / "local.responses"
            tape.write_bytes(encode({"method": "generateContentStream", "response": [response]}))
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "GOOGLE_"))}
            env.update(GEMINI_CLI_HOME=tmp, GEMINI_API_KEY="unused-local-fixture", GEMINI_FORCE_FILE_STORAGE="true",
                       GEMINI_PTY_INFO="child_process", GEMINI_CLI_TRUST_WORKSPACE="true")
            cli = ["node", os.environ["AGENTHANDOFF_TEST_GEMINI_JS"]]
            version = subprocess.check_output(cli + ["--version"], env=env, cwd=project, timeout=60)
            self.assertEqual(version.strip(), b"0.70.0")
            result = subprocess.run(cli + ["--fake-responses-non-strict", str(tape), "-m", "gemini-3.5-flash-lite",
                                    "-p", prompt, "--output-format", "json"], env=env, cwd=project,
                                    check=True, capture_output=True, timeout=90)
            sid = json.loads(result.stdout)["session_id"]
            cap = run("export_gemini.py", "capture", "--session-id", sid, "--output-dir", d, "--work-dir", d, env=env)
            snapshot = json.loads(Path(cap["snapshot"]).read_bytes())
            self.assertEqual([t[2] for t in texts(snapshot)], [[(1, prompt)], [(1, "Paris.")]])
            check_skill(self, d, cap)


def check_skill(test, directory, cap):
    meta = directory / "metadata.json"
    meta.write_text(json.dumps({"description": "Continue the question about the French capital.",
        "summary": "The user asked for the capital of France. The assistant identified Paris.",
        "questions": [{"file": "001.md", "question": "Which capital did the user ask about?"},
                      {"file": "002.md", "question": "Which city did the assistant identify?"}]}), encoding="utf8")
    args = ["--skill-dir", cap["skillDir"], "--snapshot", cap["snapshot"]]
    run("generator.py", "finalize", *args, "--metadata", meta)
    result = run("generator.py", "verify", *args)
    test.assertTrue(result["complete"])
    test.assertEqual(result["comparison"], "frozen-source-and-bytes")
