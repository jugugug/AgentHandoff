"""Optional offline client checks. Clients talk to a loopback response fixture."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff/scripts"
QUESTION = "Preserve this greeting 问候"
ANSWER = "收到 greeting 🧭"


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        chunks = [({"role": "assistant", "content": ANSWER}, None), ({}, "stop")]
        body = "".join("data: " + json.dumps({"id": "chatcmpl-example", "object": "chat.completion.chunk",
                        "model": "local", "created": 1, "choices": [
                            {"index": 0, "delta": delta, "finish_reason": reason}]}) + "\n\n"
                       for delta, reason in chunks) + "data: [DONE]\n\n"
        if "messages" in self.path:
            events = [{"type": "message_start", "message": {"id": "example", "model": "deepseek-v4-pro",
                       "usage": {"input_tokens": 3, "output_tokens": 0}}},
                      {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ANSWER}},
                      {"type": "content_block_stop", "index": 0},
                      {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1}},
                      {"type": "message_stop"}]
            body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(body.encode())


@contextmanager
def model():
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()


def cli(root, env, *args):
    proc = subprocess.run(args, cwd=root, env=env, capture_output=True, timeout=90)
    if proc.returncode:
        raise AssertionError((proc.stderr + proc.stdout)[-3000:].decode("utf8", "replace"))
    return proc.stdout


def pipeline(root, env, name, options, expected):
    def run(script, *args):
        return json.loads(cli(root, env, sys.executable, "-X", "utf8", SCRIPTS / script, *args))
    captured = run("export_" + name + ".py", "capture", *options, "--output-dir", root, "--work-dir", root)
    snap = json.loads(Path(captured["snapshot"]).read_bytes())
    actual = [(m["role"], [p["text"] for p in m["parts"]]) for t in snap["turns"] for m in t["messages"]]
    assert actual == expected, repr(actual)[:600]
    meta = root / "navigation.json"
    meta.write_text(json.dumps({"description": "Greeting exchange", "summary": "A greeting was acknowledged.",
                    "questions": [{"file": Path(filename).name, "question": "Which greeting was exchanged?"}
                                  for filename in captured["files"]]}), encoding="utf8")
    opts = ["--skill-dir", captured["skillDir"], "--snapshot", captured["snapshot"]]
    run("generator.py", "finalize", *opts, "--metadata", meta)
    assert run("generator.py", "verify", *opts)["complete"]


class NativeClientTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("AGENTHANDOFF_TEST_KIMI_JS"), "Set AGENTHANDOFF_TEST_KIMI_JS")
    def test_kimi_headless(self):
        with TemporaryDirectory() as tmp, model() as url:
            root = Path(tmp)
            env = dict(os.environ, KIMI_CODE_HOME=tmp, HOME=tmp, USERPROFILE=tmp)
            (root / "config.toml").write_text(
                f'default_model = "local"\ntelemetry = false\n[providers.local]\ntype = "openai"\n'
                f'base_url = "{url}"\napi_key = "fixture"\n[models.local]\nprovider = "local"\n'
                'model = "local"\nmax_context_size = 128000\n', encoding="utf8")
            cli(root, env, os.getenv("AGENTHANDOFF_TEST_NODE", "node"), env["AGENTHANDOFF_TEST_KIMI_JS"],
                "-p", QUESTION)
            state, = (root / "sessions").glob("*/*/state.json")
            env["KIMI_CODE_SESSION_ID"] = json.loads(state.read_bytes())["id"]
            pipeline(root, env, "kimi", [], [("user", [QUESTION]), ("assistant", [ANSWER])])

    @unittest.skipUnless(os.getenv("AGENTHANDOFF_TEST_MIMO"), "Set AGENTHANDOFF_TEST_MIMO")
    def test_mimo_headless(self):
        import sqlite3
        with TemporaryDirectory() as tmp, model() as url:
            root = Path(tmp)
            config = {"provider": {"local": {"npm": "@ai-sdk/openai-compatible", "name": "local",
                      "options": {"baseURL": url, "apiKey": "fixture"}, "models": {"local": {"name": "local"}}}}}
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, MIMOCODE_HOME=tmp,
                       MIMOCODE_CONFIG_CONTENT=json.dumps(config), MIMOCODE_DISABLE_MODELS_FETCH="true",
                       MIMOCODE_DISABLE_AUTOUPDATE="true")
            cli(root, env, env["AGENTHANDOFF_TEST_MIMO"], "run", "--model", "local/local", QUESTION)
            with sqlite3.connect(root / "data/mimocode.db") as db:
                sid, = db.execute("SELECT id FROM session WHERE parent_id IS NULL").fetchone()
                source_text, = db.execute("SELECT json_extract(p.data,'$.text') FROM part p JOIN message m ON m.id=p.message_id WHERE m.session_id=? AND json_extract(m.data,'$.role')='user' AND json_extract(p.data,'$.type')='text'", (sid,)).fetchone()
                self.assertIn(QUESTION, source_text)
            db.close()
            pipeline(root, env, "mimo", ["--session-id", sid], [("user", [source_text]), ("assistant", [ANSWER])])

    @unittest.skipUnless(os.getenv("AGENTHANDOFF_TEST_DSH_JS"), "Set AGENTHANDOFF_TEST_DSH_JS")
    def test_dsh_sdk(self):
        with TemporaryDirectory() as tmp, model() as url:
            root = Path(tmp)
            env = dict(os.environ, DSH_HOME=tmp, HOME=tmp, USERPROFILE=tmp, DSH_TELEMETRY_DISABLED="1",
                       DEEPSEEK_BASE_URL=url.removesuffix("/v1"), DEEPSEEK_API_KEY="fixture")
            runtime = os.getenv("AGENTHANDOFF_TEST_NODE", "node")
            env["PATH"] = str(Path(runtime).parent) + os.pathsep + env["PATH"]
            with (root / "stderr.log").open("wb") as stderr, subprocess.Popen(
                    [runtime, env["AGENTHANDOFF_TEST_DSH_JS"], "--profile", "sdk"], cwd=root, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr) as child:
                queue = Queue()

                def reader():
                    for line in child.stdout:
                        queue.put(json.loads(line))
                    queue.put(None)

                def request(rid, method, params):
                    body = dict(jsonrpc="2.0", id=rid, method=method, params=params)
                    child.stdin.write(json.dumps(body).encode() + b"\n")
                    child.stdin.flush()

                def until(predicate):
                    while True:
                        try:
                            item = queue.get(timeout=60)
                        except Empty as exc:
                            raise AssertionError((root / "stderr.log").read_bytes()[-2000:]) from exc
                        if item is None or "error" in item:
                            raise AssertionError((item, (root / "stderr.log").read_bytes()[-2000:]))
                        if predicate(item):
                            return item

                Thread(target=reader, daemon=True).start()
                try:
                    request(1, "initialize", dict(cwd=tmp, provider="deepseek-official", model="deepseek-v4-pro"))
                    until(lambda item: item.get("id") == 1)
                    request(2, "session/prompt", dict(sessionId="main", contentBlocks=[{"type": "text", "text": QUESTION}]))
                    until(lambda item: item.get("params", {}).get("event", {}).get("type") == "turn/end")
                    request(3, "shutdown", {})
                    child.wait(timeout=20)
                finally:
                    if child.poll() is None:
                        child.kill()
            pipeline(root, env, "dsh", ["--session-id", "main"], [("user", [QUESTION]), ("assistant", [ANSWER])])
