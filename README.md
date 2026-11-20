# AgentHandoff

**Carry everything. Read only what you need.**

Export a selected agent conversation as a self-contained Skill. The invoking model writes a **Summary** and an **Index**. Python copies the captured User/Assistant **Conversation** text and verifies it against a frozen snapshot. The receiving agent can open just the files needed to continue.

## Source support

| Source | Selection and capture | Validation on Windows |
|---|---|---|
| Codex | Current `CODEX_THREAD_ID`, official App Server `thread/read` | Real active Codex Desktop thread, CLI 0.171.0-alpha.13 |
| OpenCode | Explicit session ID and database path, or official JSON export with matching ID | Real OpenCode 1.2.0 CLI with a synthetic session, both SQLite and exported JSON |
| Claude Code | Current Skill-substituted UUID or explicit UUID, source project directory and official Python SDK | SDK 0.2.186 read an isolated synthetic JSONL session, through final verification. Interactive Claude Code invocation awaits testing |
| Gemini CLI | Manual local JSON from `/chat share` in the selected chat | Official export layout exercised with synthetic inputs through capture, finalize and verify. Experimental until tested with a live client export |

The OpenCode reader opens one read-only SQLite transaction and does not start the source CLI. For unsupported schemas, unresolved chronological ties or alternate storage, use the official JSON export. The file importer rejects unresolved reverts and mixed-session parts. OpenCode stored text may include synthetic text. [Export implementation](https://github.com/anomalyco/opencode/blob/v1.2.0/packages/opencode/src/cli/cmd/export.ts) · [Storage schema](https://github.com/anomalyco/opencode/blob/v1.2.0/packages/opencode/src/session/session.sql.ts)

Claude capture follows the SDK-visible main-session chain. The SDK filters internal and sidechain records, may skip malformed upstream lines, and may return a compaction summary. AgentHandoff cannot report counts for records the SDK never returned. [Session reader](https://platform.claude.com/docs/en/agent-sdk/python) · [Skill session substitution](https://code.claude.com/docs/en/skills)

Gemini exports the model's current history as a JSON array. Roles can include setup text, expanded prompts and compressed context. The file contains no session ID or client version, so the manifest identifies the selected file by SHA-256. [Share command](https://geminicli.com/docs/reference/commands/) · [JSON serialization](https://github.com/google-gemini/gemini-cli/blob/main/packages/cli/src/ui/utils/historyExportUtils.ts)

## Use

1. Copy the entire [agent-handoff](agent-handoff/) folder to the source harness's skills directory. For example, use `.agents/skills/agent-handoff/` in a Codex project or `.claude/skills/agent-handoff/` in a Claude Code project. You can also point a file-capable agent directly to [SKILL.md](agent-handoff/SKILL.md).
2. In the source chat, ask “Use agent-handoff to export this conversation.” For a manual import, supply the exact export file. Specify an output directory if desired.
3. The agent follows the [Codex](agent-handoff/harnesses/codex.md), [OpenCode](agent-handoff/harnesses/opencode.md), [Claude Code](agent-handoff/harnesses/claude-code.md) or [Gemini CLI](agent-handoff/harnesses/gemini-cli.md) guide. Each guide includes the capture command. Capture creates a pending folder and a separate frozen snapshot.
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
| Kimi Code | Skills, current-chat Markdown export and named-session ZIP with wire/context logs. [CLI reference](https://github.com/MoonshotAI/kimi-cli/blob/main/docs/en/reference/kimi-command.md) | Test versioned wire replay across compaction, forks and subagent events. Markdown headings alone cannot establish role boundaries. |
| DeepSeek Harness | Skills and a session persistence service with an explicit read handle; the backend may vary. [Persistence contract](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/session/session-persistence/README.md) | Bind a read handle to the invoking session and validate event projection, including interrupted streams. |
| MiMo Code | Skills and a searchable SQLite history. [Release notes](https://mimo.mi.com/docs/en-US/updates/feature/mimo-code) | Verify current-session identity and message ordering against the actual MiMo schema before reusing any OpenCode assumptions. |
| ZCode | Per-agent custom skills. [Skill documentation](https://zcode.z.ai/cn/docs/skill) | A stable mapping from the active engine to its transcript and branch is unverified. |
| WorkBuddy | Skills, local/cloud tasks and conversation editing. [Task conversations](https://www.codebuddy.cn/docs/workbuddy/Conversation) | Need a structured local transcript for a specific task and evidence of how edits affect history. Diagnostic logs have a different purpose. |
| TRAE | Skills and several IDE/Work surfaces. [Official release notes](https://www.trae.ai/changelog) | Need a versioned export sample for a named conversation and a verified way to distinguish task and subagent text. |
| Google Antigravity | Workspace and global Skills on App, CLI and IDE. [Skill documentation](https://antigravity.google/docs/skills) | Current-session transcript access and message boundaries across these surfaces remain unverified. |

## Reproduce the checks

```sh
python -X utf8 -m unittest discover -s tests -v
```

The suite exercises the CLI, generator, index coverage, tampering, unknown inputs, missing identity, source errors, non-text exclusions, Unicode paths and a 1,050-message projection. In a full Git checkout it builds a package with the published v1 exporter and verifies it with v2, then checks the reverse direction for Codex. Install the optional Claude SDK to enable its real local-reader test. Set `AGENTHANDOFF_TEST_OPENCODE` to the absolute path of an OpenCode 1.2.0 executable to enable isolated CLI import/export tests. These tests use synthetic records. The live Codex test was performed separately. macOS and Linux client runs remain pending.

[MIT license](LICENSE)
