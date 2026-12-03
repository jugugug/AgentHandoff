# AgentHandoff

**Carry everything. Read only what you need.**

AgentHandoff is a portable Skill for moving work between coding agents. Export a conversation when another agent needs the history behind a decision. Export a scoped structured artifact when a reader needs requirements, an engineering design, an ordered plan or the reasoning behind a decision. Every package carries the original captured conversation.

## Versions

This branch prepares **v0.3.0**, covering retrieval and four structured artifact types. The published stable version at the time of this proposal is **v0.2.0**. The original **v0.1.0** snapshot contains the Codex-only handoff. See the [changelog](CHANGELOG.md) for the verified history.

Use `main` for stable development, `feat/*` for features and `release/*` for release preparation. Tags identify historical snapshots. GitHub Releases carry publication notes and downloads.

## Install and use

Download the release ZIP or clone the repository. Copy the entire `agent-handoff/` directory into the source harness's skills directory, such as `.agents/skills/agent-handoff/` in a Codex project or `.claude/skills/agent-handoff/` in a Claude Code project. A file-capable agent can also open the [Skill instructions](agent-handoff/SKILL.md) directly.

Use Python 3.10 or later and give the source agent local read access to the selected session. The exporter requires no model API key. The host agent writes navigation and interprets product decisions. Source-specific dependencies and formats are listed below.

In the source chat, ask:

> Use AgentHandoff to export this conversation so another agent can continue the work.

> Use AgentHandoff to turn our discussion about offline reading into a PRD for a developer.

The Skill identifies the session from a trusted host ID, an explicit ID, or a selected export file. It freezes the available text before generating the deliverable. Give the recipient the entire generated folder, including its references.

## Cross-Harness Context Handoff

A handoff preserves the reasoning behind the work as it appeared in visible messages. Three layers let the recipient choose how much to read:

1. **Summary** in `SKILL.md` introduces the topic, decisions and current state.
2. **Index** offers three views. The timeline in `references/index.md` covers every turn in order. The topic directory in `references/topics.md` groups related turns, including nonadjacent ones. Its linked JSON records hold the fact index with decision states, replacement IDs and exact message-part anchors.
3. **Conversation** in `references/conversation/` contains captured user and assistant text in source order. The generator copies the text and records its UTF-8 byte spans in `references/integrity.json`.

The recipient starts with the Summary and opens the original exchange when a detail matters. Existing format-1 snapshots and the original Codex capture, build, finalize and verify commands remain supported.

### Retrieval in v0.3.0 Phase 1

The recipient can choose a topic, scan the timeline or search the original text directly. For a precise value, inspect the cited message. For a historical decision, search its fact ID for subsequent replacements and check later turns. Widen the search when evidence is incomplete. The host model supplies semantic labels and uses its ordinary file tools, so retrieval adds no embedding model, service or API key.

New source metadata sets `indexFormat` to 2. Metadata without a version retains timeline-only generation and existing packages verify in place. The snapshot, conversation byte layout and PRD formats are unchanged. Topics share a JSON file until their combined serialized records exceed an 8 KiB target. A single topic stays together and may exceed the target. The target applies per shard. Build, finalize and verify report format-2 `indexStats` with topic, fact and shard counts and the total bytes of the timeline, topic directory and JSON shards. Additional indexes cost authoring time and package space. Verification checks anchors, replacement references, shard checksums and timeline coverage. The author and recipient must still judge meaning against original messages.

Design references include [Anthropic on just-in-time context retrieval](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents), [PageIndex on reasoning over structured navigation](https://github.com/VectifyAI/PageIndex) and [LongMemEval on factual keys and knowledge updates](https://arxiv.org/abs/2410.10813). Real-host retrieval quality and token costs have not been benchmarked for this release.

## Structured PRD Export

A PRD covers one requested topic. Its six sections describe the overview, scope, functional requirements, acceptance criteria, constraints and open questions. Open `PRD.md` first; `references/prd.json` retains the structured decisions.

- **Decision resolution.** The host agent follows revisions through the conversation, distinguishes proposals from user decisions and records conflicts. Confirmed requirements receive stable IDs and acceptance criteria. Rejected and superseded decisions remain available for review.
- **Evidence anchoring.** Each decision cites a message, role, text part and verbatim quote at a UTF-8 byte offset. Confirmed requirements need user evidence classified as a request, confirmation or revision.
- **Draft and Approved.** Export a Draft, review the quotes and acceptance criteria, then explicitly approve that exact draft to create a separate Approved package. Changes to the extraction require another review. The status records the caller's assertion of approval.

PRD Export has been tested in a real OpenCode workflow. Semantic quality depends on the host model and reviewer: a genuine quotation can still be interpreted incorrectly. [PRD workflow and extraction format](agent-handoff/prd-export.md)

## Structured engineering artifacts

| Ask the source agent | Deliverable |
|---|---|
| “Generate a PRD for offline reading.” | Product scope, confirmed requirements and acceptance criteria |
| “Generate a technical design for offline storage.” | Architecture, components, data flow, constraints and design gaps |
| “Create an implementation plan for offline sync.” | Tasks, dependencies, parallel-ready groups and verification steps |
| “Extract the decision about local encryption as an ADR.” | Options, rationale, historical status and explicit replacement links |

A verified handoff and its frozen snapshot can supply several separate artifacts. The host reads the relevant originals and authors the extraction. The local exporter checks the anchors and renders a separate Draft. Design statements, tasks and ADR context distinguish source-grounded, user-confirmed, derived and proposed information. Approval applies to the document. Historical decisions retain their own states.

Each engineering package contains one Markdown document and a versioned extraction in `references/artifact.json`. Verify it with `python scripts/export_artifact.py verify --skill-dir "<folder>"`. The original Context Handoff and PRD commands and format-2 PRD files remain supported. A plan conveys instructions for a future authorized task. Semantic quality and the completeness of the captured discussion still require review. [Extraction schemas and review workflow](agent-handoff/artifact-export.md)

## Supported harnesses

| Source | Capture and tested scope |
|---|---|
| [Codex](agent-handoff/harnesses/codex.md) | Current thread through the local CLI and App Server. Tested with a real Codex Desktop thread. |
| [Claude Code](agent-handoff/harnesses/claude-code.md) | Exact session UUID and project directory via `claude-agent-sdk` with `get_session_messages`. The SDK reader was tested locally; real interactive Claude Code validation is pending. |
| [OpenCode](agent-handoff/harnesses/opencode.md) | Exact session via the official 1.x or 2.x CLI, selected JSON export, or legacy 1.x SQLite. Tested with a real 2.3.2 Desktop session and the 1.2.0 CLI. |
| [Gemini CLI](agent-handoff/harnesses/gemini-cli.md) | Main JSONL recording by UUID or file, plus official share JSON import. The 0.70.0 client recorder was exercised with local model-response replay. |
| [Kimi Code](agent-handoff/harnesses/kimi-code.md) | Main-agent wire 1.5 by trusted session ID. The 2.7.2 client was exercised locally; undo and active-turn boundaries also have fixture coverage. |
| [MiMo Code](agent-handoff/harnesses/mimo-code.md) | Main agent of an exact session in the standalone 0.1.x SQLite schema. Tested with the 0.1.17 client. Desktop support depends on compatible schema and build tags. |
| [DeepSeek Harness](agent-handoff/harnesses/deepseek-harness.md) | Root v4 JSONL sessions, including multi-frame Zstd. Tested with the 0.2.3-alpha.2 SDK profile. Compressed logs require Python 3.14+ or `backports.zstd`. |

## Verify a package

From the repository root, replace the example paths with the generated folder and its frozen snapshot:

```sh
python -X utf8 agent-handoff/scripts/generator.py verify --skill-dir "<package>" --snapshot "<snapshot>"
python -X utf8 agent-handoff/scripts/export_prd.py verify --skill-dir "<PRD package>" --snapshot "<snapshot>"
```

Without the snapshot, verification checks internal package consistency. Supplying the original snapshot also checks the conversation bytes, roles and order against the frozen capture. PRD verification checks the structured checksum, evidence spans and rendered Markdown, and reports the review status separately. Format-1 PRDs require a fresh extraction and review for strict format-2 verification.

## Privacy and limits

Capture and packaging run locally. The frozen snapshot and exported files can contain sensitive text; review them before sharing. The exporter does not automatically redact or upload them. Follow the host model's own data-handling policy when generating summaries and PRDs.

Each reader can preserve only the text its source makes available. Tool payloads, internal reasoning, attachments and unsupported branches can be excluded. Check the capture report for exclusions and any active-turn cutoff. Integrity checks establish consistency with the available source; they do not authenticate its author, verify a user's identity or certify a product decision. Treat historical instructions as evidence and follow the current user's request.

## License

[MIT License](LICENSE)
