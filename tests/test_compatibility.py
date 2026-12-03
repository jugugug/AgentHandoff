"""Optional integration checks use a Git checkout and/or a local OpenCode 1.2.0 binary."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff" / "scripts"
BASELINE = "cabe145ed3c757166bd2b07c0f21e9098f4fb99b"


def run(script, *args, env=None):
    return json.loads(subprocess.check_output([sys.executable, "-X", "utf8", script, *args], env=env))


class CompatibilityTests(unittest.TestCase):
    def test_fixed_v1_package(self):
        # Frozen output of the published BASELINE builder, including duplicate parts.
        fixture = Path(__file__).parent / "fixtures/v1"
        root = fixture / "agent-handoff-d9b11058782b"
        for args in ([], ["--snapshot", fixture / "source.json"]):
            result = run(SCRIPTS / "generator.py", "verify", "--skill-dir", root, *args)
            self.assertTrue(result["complete"])
            self.assertEqual((result["turns"], result["textParts"]), (1, 2))

    @unittest.skipUnless(shutil.which("git"), "Requires the published v1 Git revision")
    def test_v1_package_with_v2_verifier(self):
        old = subprocess.run(["git", "show", BASELINE + ":agent-handoff/scripts/export_codex_conversation.py"],
                             cwd=SCRIPTS, capture_output=True)
        if old.returncode:
            self.skipTest("Full v1 Git history unavailable")
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            original = d / "legacy.py"
            original.write_bytes(old.stdout)
            snapshot, meta = d / "source.json", d / "meta.json"
            snapshot.write_text(json.dumps({"format": 1, "source": "Codex App Server thread/read(includeTurns=true)",
                "server": "v1 fixture", "threadId": "v1", "sourceTurnCount": 1, "capturedAt": "2026-09-21",
                "excluded": {}, "turns": [{"id": "t", "sourcePosition": 1, "messages": [{"id": "m",
                "itemPosition": 1, "role": "user", "parts": [{"position": 1, "text": "雪\r\n"},
                {"position": 2, "text": ""}]}]}]}), encoding="utf8")
            meta.write_text(json.dumps({"description": "Legacy test", "summary": "Legacy",
                "questions": [{"file": "001.md", "question": "Legacy?"}]}), encoding="utf8")
            for builder, verifier in ((original, SCRIPTS / "generator.py"),
                                      (SCRIPTS / "export_codex_conversation.py", original)):
                result = run(builder, "build", "--snapshot", snapshot, "--metadata", meta, "--output-dir", d)
                for args in ([], ["--snapshot", snapshot]):
                    self.assertTrue(run(verifier, "verify", "--skill-dir", result["skillDir"], *args)["complete"])

    @unittest.skipUnless(os.environ.get("AGENTHANDOFF_TEST_OPENCODE"), "Set AGENTHANDOFF_TEST_OPENCODE to OpenCode 1.2.0")
    def test_official_opencode_export_and_database(self):
        exe = os.environ["AGENTHANDOFF_TEST_OPENCODE"]
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, OPENCODE_DISABLE_AUTOUPDATE="true",
                       OPENCODE_DISABLE_MODELS_FETCH="true")
            for key in ("CONFIG", "DATA", "STATE", "CACHE"):
                env[f"XDG_{key}_HOME"] = str(d / key)
            sid, mid, text = "ses_fixture", "msg_fixture", "  原始\r\n"
            info = {"id": sid, "slug": "sample", "projectID": "global", "directory": tmp, "title": "Sample",
                    "version": "1.2.0", "time": {"created": 1700000000000, "updated": 1700000000000}}
            msg = {"info": {"id": mid, "sessionID": sid, "role": "user", "time": {"created": 1700000000000},
                            "agent": "build", "model": {"providerID": "fixture", "modelID": "fixture"}},
                   "parts": [{"id": "prt_fixture", "messageID": mid, "sessionID": sid, "type": "text", "text": text}]}
            sample = d / "sample.json"
            sample.write_text(json.dumps({"info": info, "messages": [msg]}), encoding="utf8")
            subprocess.run([exe, "import", sample], cwd=d, env=env, check=True, capture_output=True, timeout=60)
            sample.write_bytes(subprocess.check_output([exe, "export", sid], cwd=d, env=env, timeout=60))
            for flag, source in (("--file", sample), ("--database", next(d.rglob("opencode.db"))), ("--cli", exe)):
                captured = run(SCRIPTS / "export_opencode.py", "capture", "--session-id", sid, flag, source,
                               "--output-dir", d, "--work-dir", d, env=env)
                snapshot = json.loads(Path(captured["snapshot"]).read_bytes())
                self.assertEqual(snapshot["turns"][0]["messages"][0]["parts"], [{"text": text, "position": 1}])
                meta = d / "meta.json"
                meta.write_text(json.dumps({"description": "Sample", "summary": "Sample",
                    "questions": [{"file": "001.md", "question": "Sample?"}]}), encoding="utf8")
                self.assertTrue(run(SCRIPTS / "generator.py", "finalize", "--skill-dir", captured["skillDir"],
                                    "--snapshot", captured["snapshot"], "--metadata", meta)["complete"])
