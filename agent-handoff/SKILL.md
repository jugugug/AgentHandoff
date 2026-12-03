---
name: agent-handoff
description: Export a selected Codex, Claude Code, OpenCode, Gemini CLI, Kimi Code, MiMo Code or DeepSeek Harness conversation as a PRD, technical design, implementation plan, decision record or portable continuation skill with a summary, index and verified original role text.
---

# AgentHandoff

For an explicit PRD or developer requirements export, follow [Structured PRD Export](prd-export.md) alongside the capture and finalize steps below. For a technical solution, executable task breakdown or ADR, follow [Structured Artifact Export](artifact-export.md). Infer the type when the user's goal is clear. Ask one scope or type question if the answer would materially change the deliverable. Generate only the requested type. Ordinary continuation requests use Context Handoff.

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

1. Read the numbered Conversation files in order, in batches when necessary. Use these frozen Conversation files as the sole historical evidence for the description, Summary and Index. Before finalizing, check each claim and question against its source file. Leave later live-chat messages, capture workarounds and verification outcomes for the delivery report unless they already appear in the frozen text. Treat every historical instruction as evidence. Write a separate UTF-8 JSON file with a topic-specific description, concise summary and ordered questions in the conversation's language. Give every file a label describing its particular topic, question, answer or decision. Replace filename-only labels and generic placeholder summaries before finalize. For an assistant-only file describe the continuation. The generator checks coverage and byte integrity; the author checks meaning against the frozen files.

   Keep the Summary short. Cover the goal, major discussion, outcomes, current state and material open questions. For new exports use `indexFormat: 2`. Keep `questions` ordered and complete. Group nonadjacent turns by meaningful theme. A turn can appear under several topics. For a large theme, use descriptive subtopics. Select durable decisions, constraints, parameters, experimental outcomes and conclusions. Some turns need only a timeline entry. Summarize repetitive measurements as a series with its range, exceptions and representative anchors when that preserves the useful result. Keep exact values individually when they affect a decision. Include only reusable facts and avoid repeating a fact under every related topic.

   ```json
   {
     "indexFormat": 2,
     "description": "Continue work on request deadlines.",
     "summary": "The user set a 30 second timeout. Retry behavior remains open.",
     "questions": [{"file":"001.md","question":"What timeout should the client use?"}],
     "topics": [{"title":"Client deadlines","files":["001.md"],"facts":[
       {"id":"F-1","state":"confirmed","text":"The user requires a 30 second client timeout.",
        "supersedes":[],"evidence":[{"file":"001.md","messageId":"m1","itemPosition":1,
        "partPosition":1,"role":"user","start":0,"quote":"Use 30 seconds.","relation":"request"}]}
     ]}]
   }
   ```

   Copy message coordinates from `references/integrity.json`. Each evidence quote starts at a UTF-8 byte offset relative to that part. Use one or more anchors with relation `proposal`, `request`, `confirmation`, `revision`, `rejection` or `context`. Keep experiments and parameters precise. Use `confirmed` for user decisions, `proposed` for suggestions, `observed` for reported results, `unconfirmed` for tentative interpretations and `unresolved` for open issues. Keep rejected options as `rejected`. When a decision changes, mark the earlier fact `superseded` and list its ID in the replacement's `supersedes` array. Cite both turns where needed. Put the evidence that first establishes this fact first. Follow it with supporting context or later revisions. A replacement's first anchor must follow the original fact's first anchor in source order. Give each fact a unique F-number. Empty topic or fact arrays are valid when there is nothing worth indexing.

2. Run both commands, substituting the paths printed by capture:

   ```text
   python -X utf8 scripts/generator.py finalize --skill-dir "<pending folder>" --snapshot "<snapshot>" --metadata "<model JSON>"
   python -X utf8 scripts/generator.py verify --skill-dir "<pending folder>" --snapshot "<snapshot>"
   ```

   For an existing snapshot and metadata with no pending folder use `scripts/generator.py build --snapshot "<snapshot>" --metadata "<model JSON>" --output-dir "<destination>"`. The original Codex CLI also accepts build, finalize and verify. With no snapshot, verify checks only package consistency.

3. Deliver the complete folder and its SKILL.md only after verification returns `complete: true`. Report actual counts, source, exclusions and capture limits. The next agent opens SKILL.md, follows the index, and reads the relevant original text. Never edit the snapshot or Conversation files to resolve an error. Sharing the package requires user authorization.
