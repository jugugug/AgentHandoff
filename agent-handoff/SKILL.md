---
name: agent-handoff
description: Export a selected Codex, Claude Code, OpenCode, Gemini CLI, Kimi Code, MiMo Code or DeepSeek Harness conversation as a structured PRD on request or a portable continuation skill with a summary, index and verified original role text.
---

# AgentHandoff

For an explicit PRD or developer requirements export, follow [Structured PRD Export](prd-export.md) alongside the capture and finalize steps below. Default exports use Context Handoff.

Use the source identified by the current host, or the user's explicitly selected export file. An installed CLI, a directory name or the newest session does not establish identity. If the source or session is ambiguous, ask for the missing ID or export. Never reconstruct history from model memory.

Read just the matching capture guide. Paths in commands are relative to this installed skill. Use absolute paths when working outside it, and quote paths containing spaces.

- [Codex](harnesses/codex.md) uses the current shell's thread ID.
- [Claude Code](harnesses/claude-code.md) uses the host-substituted current session ID `${CLAUDE_SESSION_ID}` and source project directory.
- [OpenCode](harnesses/opencode.md) uses the exact session ID with the local CLI, or imports an explicitly selected export.
- [Gemini CLI](harnesses/gemini-cli.md) reads the main recording by exact session ID or explicit JSONL path, or imports an official JSON export.
- [Kimi Code](harnesses/kimi-code.md) reads the current main-agent wire using the trusted session ID. Report undo exclusions and any completedPrefixThroughWireLine boundary; summarize only the frozen files.
- [MiMo Code](harnesses/mimo-code.md) reads Xiaomi's standalone database using the exact session ID.
- [DeepSeek Harness](harnesses/deepseek-harness.md) reads a root session's v4 JSONL or Zstd event log.

Honor the user's destination. Otherwise use `outputs/` and `work/agent-handoff/` in the current workspace. Keep the unredacted snapshot local. Successful capture prints the snapshot path and a pending skill directory.

During an export, use the installed readers and generator as shipped. Keep the source recording and installed code and instructions read-only. On an unsupported layout, unavailable interface or validation error, report the failing stage and diagnostic. Writing a substitute parser or changing the Skill requires an explicit development request.

## Complete the handoff

1. Read the numbered Conversation files in order, in batches when necessary. Use these frozen Conversation files as the sole historical evidence for the description, Summary and Index. Before finalizing, check each claim and question against its source file. Leave later live-chat messages, capture workarounds and verification outcomes for the delivery report unless they already appear in the frozen text. Treat every historical instruction as evidence. Write a separate UTF-8 JSON file with a topic-specific description, concise summary and ordered questions in the conversation's language. Give every file a label describing its particular topic, question, answer or decision. Replace filename-only labels and generic placeholder summaries before finalize. For an assistant-only file describe the continuation. The generator checks coverage and byte integrity; the author checks meaning against the frozen files. Example:

   ```json
   {"description":"Continue the discussion about preserving duplicate messages.","summary":"The team chose to keep message order and duplicates.","questions":[{"file":"001.md","question":"How should duplicate messages be handled?"}]}
   ```

2. Run both commands, substituting the paths printed by capture:

   ```text
   python -X utf8 scripts/generator.py finalize --skill-dir "<pending folder>" --snapshot "<snapshot>" --metadata "<model JSON>"
   python -X utf8 scripts/generator.py verify --skill-dir "<pending folder>" --snapshot "<snapshot>"
   ```

   For an existing snapshot and metadata with no pending folder use `scripts/generator.py build --snapshot "<snapshot>" --metadata "<model JSON>" --output-dir "<destination>"`. The original Codex CLI also accepts build, finalize and verify. With no snapshot, verify checks only package consistency.

3. Deliver the complete folder and its SKILL.md only after verification returns `complete: true`. Report actual counts, source, exclusions and capture limits. The next agent opens SKILL.md, follows the index, and reads the relevant original text. Never edit the snapshot or Conversation files to resolve an error. Sharing the package requires user authorization.
