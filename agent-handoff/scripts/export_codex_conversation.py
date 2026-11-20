#!/usr/bin/env python3
"""Codex-only text export. The model supplies navigation, never source text."""
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time


from generator import ExportError, freeze, require, run_cli


def read_thread(codex, timeout):
    thread_id = os.environ.get("CODEX_THREAD_ID", "")
    require(thread_id.strip(), "CODEX_THREAD_ID is missing. Run capture inside the source Codex conversation.")
    executable = shutil.which(codex)
    require(executable, "Codex executable not found. Supply --codex with the installed executable path.")
    env = os.environ.copy()
    if not env.get("CODEX_HOME"):
        env["CODEX_HOME"] = str(Path.home() / ".codex")
    require(timeout > 0, "Timeout must be positive.")
    deadline = time.monotonic() + timeout
    inbox = queue.Queue()
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [executable, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=errors, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

        def receive():
            try:
                for line in process.stdout:
                    inbox.put(json.loads(line))
            except (ValueError, OSError) as exc:
                inbox.put(ExportError("Invalid App Server response: " + str(exc)))
            finally:
                inbox.put(ExportError("App Server exited before replying."))

        reader = threading.Thread(target=receive, daemon=True)
        reader.start()

        def send(message):
            process.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
            process.stdin.flush()

        def request(number, method, params):
            send({"id": number, "method": method, "params": params})
            while True:
                remaining = deadline - time.monotonic()
                require(remaining > 0, "App Server request timed out.")
                try:
                    message = inbox.get(timeout=remaining)
                except queue.Empty:
                    raise ExportError("App Server request timed out.") from None
                if isinstance(message, Exception):
                    raise message
                if message.get("id") != number:
                    if "id" in message and "method" in message:
                        raise ExportError("Unexpected server request during read-only export.")
                    continue
                require("error" not in message, "App Server error: " + json.dumps(message.get("error"), ensure_ascii=False))
                require("result" in message, "App Server response has no result.")
                return message["result"]

        try:
            initialized = request(1, "initialize", {"clientInfo": {"name": "agent_handoff", "version": "0.1.0"}})
            send({"method": "initialized"})
            result = request(2, "thread/read", {"threadId": thread_id, "includeTurns": True})
            require(isinstance(result.get("thread"), dict), "thread/read did not return a Thread.")
            require(result["thread"].get("id") == thread_id, "Returned thread ID differs from CODEX_THREAD_ID.")
            return result["thread"], initialized.get("userAgent", "unknown")
        except (ExportError, OSError) as exc:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            errors.seek(0)
            details = errors.read().decode("utf-8", errors="replace")[-2000:]
            raise ExportError(str(exc) + ("\nApp Server diagnostics: " + details if details else "")) from None
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            reader.join(timeout=1)
            process.stdin.close()
            process.stdout.close()


def project_thread(thread, server):
    """Select API text fields without changing strings or sorting arrays."""
    require(isinstance(thread.get("turns"), list), "Thread.turns is missing or invalid.")
    excluded = Counter()
    turns = []
    for position, turn in enumerate(thread["turns"], 1):
        require(isinstance(turn.get("items"), list), "Turn.items is missing or invalid.")
        messages = []
        for item_position, item in enumerate(turn["items"], 1):
            kind = item["type"]
            if kind == "userMessage":
                require(isinstance(item.get("content"), list), "userMessage.content must be an array.")
                parts = []
                for part_position, part in enumerate(item["content"], 1):
                    if part["type"] == "text":
                        require(isinstance(part.get("text"), str), "User text must be a string.")
                        parts.append({"position": part_position, "text": part["text"]})
                    else:
                        require(part["type"] in {"image", "localImage", "audio", "localAudio", "skill", "mention"},
                                "Unsupported user content type: " + str(part["type"]))
                        excluded["userContent:" + part["type"]] += 1
                role = "user"
            elif kind == "agentMessage":
                require(isinstance(item.get("text"), str), "agentMessage.text must be a string.")
                require(item.get("phase") in {None, "commentary", "final_answer"}, "Unsupported agentMessage phase.")
                parts = [{"position": 1, "text": item["text"]}]
                role = "assistant"
            else:
                require(kind in {"hookPrompt", "functionCallOutput", "plan", "reasoning", "commandExecution",
                                 "fileChange", "mcpToolCall", "dynamicToolCall", "collabAgentToolCall",
                                 "subAgentActivity", "webSearch", "imageView", "sleep", "imageGeneration",
                                 "enteredReviewMode", "exitedReviewMode", "contextCompaction"},
                        f"Unrecognized Codex item type: {kind}")
                excluded[kind] += 1
                continue
            if parts:
                messages.append({"id": item["id"], "itemPosition": item_position,
                                 "role": role, "parts": parts})
        if messages:
            turns.append({"id": turn["id"], "sourcePosition": position, "messages": messages})
    require(turns, "No User/Assistant text is available from thread/read; nothing was exported.")
    return {"format": 1, "threadId": thread["id"],
            "capturedAt": datetime.now(timezone.utc).isoformat(),
            "source": "Codex App Server thread/read(includeTurns=true)",
            "server": server, "sourceTurnCount": len(thread["turns"]),
            "excluded": dict(excluded), "turns": turns}


def capture(args):
    thread, server = read_thread(args.codex, args.timeout)
    snapshot = project_thread(thread, server)
    return freeze(snapshot, args)


def configure(command):
    command.add_argument("--codex", default="codex")
    command.add_argument("--timeout", type=float, default=45)


if __name__ == "__main__":
    sys.exit(run_cli(capture, configure))
