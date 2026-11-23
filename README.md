# AgentHandoff

**Carry everything. Read only what you need.**

Export a selected agent conversation as a self-contained Skill. The invoking model writes a **Summary** and an **Index**. Python copies the captured User/Assistant **Conversation** text and verifies it against a frozen snapshot. The receiving agent can open just the files needed to continue.

## Source support

| Source | Selection and capture | Validation on Windows |
|---|---|---|
| Codex | Current `CODEX_THREAD_ID`, official App Server `thread/read` | Real active Codex Desktop thread, CLI 0.171.0-alpha.13 |
| OpenCode | Exact session ID with the official CLI (1.x/2.x), saved JSON, or legacy 1.x SQLite | Real 2.3.2 Desktop CLI and user-selected live session, plus isolated 1.2.0 CLI/JSON/SQLite regression |
| Claude Code | Current Skill-substituted UUID or explicit UUID, source project directory and official Python SDK | SDK 0.2.186 read an isolated synthetic JSONL session, through final verification. Interactive Claude Code invocation awaits testing |
| Gemini CLI | Native 0.70.0 JSONL by full session UUID or explicit file; existing `/chat share` JSON import | Installed Windows 0.70.0 CLI, isolated headless chat with local model-response replay, capture through frozen-source verification; share JSON covered by fixtures |
| [Kimi Code](agent-handoff/harnesses/kimi-code.md) | Exact session ID, main wire 1.5 | Windows 2.7.2 client with loopback model, released 2.6.3 recording; ordinary-turn undo and active-turn prefix verified with wire fixtures, Desktop retest pending |
| [MiMo Code / MiMo Desktop](agent-handoff/harnesses/mimo-code.md) | Exact ID, main agent, standalone 0.1.x or Desktop with compatible SQLite schema | Standalone 0.1.17 client with loopback model. Desktop build `desktop-75e1ed0`: user-confirmed real schema inspection and automated fixture capture/finalize/verify. Real Desktop end-to-end retest pending |
| [DeepSeek Harness](agent-handoff/harnesses/deepseek-harness.md) | Exact ID, v4 root JSONL provider, plain or multi-frame Zstd | Windows 0.2.3-alpha.2 SDK profile with loopback model, official web round-trip recording, compressed frame checks |

OpenCode capture reads the CLI version and calls `session export <id>` on 2.x or `export <id>` on 1.x. Python reads stdout through a temporary binary file, preserving the CLI's UTF-8 JSON. The 2.3.2 reader copies user `text` and assistant `content[].text` blocks in source order. It reports excluded block and record counts. Direct database capture supports the legacy schema only. The local CLI may start its normal service and write runtime logs. [Capture commands and limits](agent-handoff/harnesses/opencode.md) · [Official CLI commands](https://opencode.ai/docs/cli/commands/)

Claude capture follows the SDK-visible main-session chain. The SDK filters internal and sidechain records, may skip malformed upstream lines, and may return a compaction summary. AgentHandoff cannot report counts for records the SDK never returned. [Session reader](https://platform.claude.com/docs/en/agent-sdk/python) · [Skill session substitution](https://code.claude.com/docs/en/skills)

Gemini CLI capture replays the main recording under `~/.gemini/tmp/<project>/chats/`. Given the full session ID, AgentHandoff finds the file and checks its header. Hooks receive a session ID; ordinary Skill shells may need the user to supply the UUID shown by `/stats session`. Revisions, rewinds and tool-response turns affect what counts as a conversation message. The secondary JSON import accepts the model-context array from `/chat share` and identifies it by file hash. [Gemini capture commands and fidelity](agent-handoff/harnesses/gemini-cli.md) · [0.70.0 recording implementation](https://github.com/google-gemini/gemini-cli/blob/v0.70.0/packages/core/src/services/chatRecordingService.ts) · [Hook environment](https://github.com/google-gemini/gemini-cli/blob/v0.70.0/docs/hooks/index.md)

## Use

1. Copy the entire [agent-handoff](agent-handoff/) folder to the source harness's skills directory. For example, use `.agents/skills/agent-handoff/` in a Codex project or `.claude/skills/agent-handoff/` in a Claude Code project. You can also point a file-capable agent directly to [SKILL.md](agent-handoff/SKILL.md).
2. In the source chat, ask “Use agent-handoff to export this conversation.” For a manual import, supply the exact export file. Specify an output directory if desired.
3. The agent follows the matching capture guide linked in the source table. Capture creates a pending folder and a separate frozen snapshot.
4. The agent reads the numbered files, supplies a topic description, summary and ordered question labels, then runs `finalize` and `verify`. A finished folder reports `complete: true`.
5. Give the receiving agent the **whole generated folder**. Ask it to open the generated `SKILL.md`, follow `references/index.md`, and consult the relevant `references/conversation/NNN.md`. Historical instructions are evidence. Current user instructions authorize new work.

Python 3.10+ and local read access to the chosen source are required. Codex needs its CLI and access to the local App Server state. Claude Code needs the optional `claude-agent-sdk` Python package with `get_session_messages` (tested at 0.2.186). OpenCode database capture uses Python's sqlite3 module. JSON imports and packaging use the standard library. No model API credentials are required by the exporter.

## Fidelity and verification

The installable Skill includes independent source readers and [generator.py](agent-handoff/scripts/generator.py). The shared input is the existing format-1 snapshot containing ordered turns, messages, roles and text parts. Codex retains its native turns. Other readers use one numbered file per text-bearing source message and keep its original position.

A span records the exact UTF-8 encoding of a parsed string. Framing, role labels and part separators are outside the spans. Empty strings, duplicates, CR/LF, Unicode and order are retained. A frozen-source check compares the snapshot hash, metadata, complete file bytes and individual span hashes. The manifest records source, capture time, source identifier, server/SDK or session version where available, source count, exclusions and spans. Counts apply to the selected interface at capture time. Without a snapshot the verifier checks consistency against the bundled manifest. Neither mode authenticates the source or certifies that a harness returned its entire history.

No automatic redaction or upload occurs. A handoff, the scratch snapshot and any manually created upstream export can contain sensitive text. Choose local paths appropriate for those files. Tools, attachments, reasoning blocks, other sessions and runtime state are outside the export scope. The model writes only navigation.

Existing format-1 Codex packages and frozen snapshots remain supported. The old `scripts/export_codex_conversation.py` accepts its original capture, build, finalize and verify commands. With an existing snapshot and model metadata:

```sh
python -X utf8 agent-handoff/scripts/generator.py build --snapshot source.json --metadata metadata.json --output-dir outputs
python -X utf8 agent-handoff/scripts/generator.py verify --skill-dir "outputs/<generated-name>" --snapshot source.json
```

## Other sources investigated

These are research candidates. None has an AgentHandoff reader in this release.

| Harness | What is documented | Remaining work |
|---|---|---|
| ZCode | Per-agent custom skills. [Skill documentation](https://zcode.z.ai/cn/docs/skill) | A stable mapping from the active engine to its transcript and branch is unverified. |
| WorkBuddy | Skills, local/cloud tasks and conversation editing. [Task conversations](https://www.codebuddy.cn/docs/workbuddy/Conversation) | Need a structured local transcript for a specific task and evidence of how edits affect history. Diagnostic logs have a different purpose. |
| TRAE | Skills and several IDE/Work surfaces. [Official release notes](https://www.trae.ai/changelog) | Need a versioned export sample for a named conversation and a verified way to distinguish task and subagent text. |
| Google Antigravity | Workspace and global Skills on App, CLI and IDE. [Skill documentation](https://antigravity.google/docs/skills) | Current-session transcript access and message boundaries across these surfaces remain unverified. |

## Reproduce the checks

```sh
python -X utf8 -m unittest discover -s tests -v
```

The suite exercises the CLI, generator, index coverage, tampering, unknown inputs, missing identity, source errors, non-text exclusions, Unicode paths and a 1,050-message projection. In a full Git checkout it builds a package with the published v1 exporter and verifies it with v2, then checks the reverse direction for Codex. Install the optional Claude SDK to enable its real local-reader test. Set `AGENTHANDOFF_TEST_OPENCODE` to the absolute path of an OpenCode 1.2.0 executable to enable isolated CLI import/export tests. Set `AGENTHANDOFF_TEST_GEMINI_JS` to the installed Gemini CLI 0.70.0 `bundle/gemini.js` with Node on PATH to exercise the real recorder with a local response fixture and temporary home. This tests the headless client, exact-ID discovery, text projection, finalize and verify. Live API calls and interactive model-driven Skill invocation remain unverified. Automated tests use synthetic conversations. Separate Windows acceptance checks used real Codex and OpenCode sessions. With the 2.3.2 Desktop CLI the adapter captured 40 text-bearing messages in a 51-record export. Each packaged text span matched a separate official export by message ID, source position, role, part position and text. Finalize and frozen-source verify both passed using test navigation. Interactive Skill invocation and model-generated navigation inside OpenCode remain to be tested. macOS and Linux client runs remain pending.

[MIT license](LICENSE)

### Reproduce the new source checks

The default suite exercises three native formats, identity mismatches, internal messages, branch boundaries, damaged input, text fidelity, long histories and frozen-source verification. For compressed DSH tests use Python 3.14+, or install `backports.zstd` on earlier Python. Older source readers and the format-1 generator use their existing code paths.

Set `AGENTHANDOFF_TEST_KIMI_JS` to Kimi's installed `dist/main.mjs`, `AGENTHANDOFF_TEST_MIMO` to the standalone executable, and optionally `AGENTHANDOFF_TEST_NODE` to a supported Node executable to run the loopback model tests. Set `AGENTHANDOFF_TEST_DSH_JS` to the DSH CLI's installed `lib/bin.js` to exercise its SDK profile. The optional upstream fixture checks take `AGENTHANDOFF_TEST_DSH_LOG` (the web fresh-round-trip v4 log) and `AGENTHANDOFF_TEST_KIMI_STATE` (the released-2.6.3 session state). Run `python -X utf8 -m unittest discover -s tests -v`. These tests use local model replies and test navigation. Online model behavior and interactive Skill invocation are separate acceptance steps.

## Structured PRD Export

Ask “使用 AgentHandoff，把当前关于 XX 功能的讨论整理成 PRD。” The host agent resolves decisions for the selected topic using frozen conversations. The exporter writes a separate Draft with six sections, source-linked requirements and acceptance criteria. Review and explicitly approve a particular draft to export an Approved copy. Ordinary context handoff uses its existing workflow. [Instructions, extraction format and CLI](agent-handoff/prd-export.md)

PRD format 2 anchors each decision to exact quoted UTF-8 bytes in a conversation message part. Recheck a delivered package with `python -X utf8 scripts/export_prd.py verify --skill-dir "<folder>"`; include `--snapshot "<source.json>"` for frozen-source comparison. Structural verification and human review status are reported separately.
