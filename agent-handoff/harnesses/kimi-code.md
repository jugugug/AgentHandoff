# Kimi Code

From the active Kimi Code shell run:

```text
python -X utf8 scripts/export_kimi.py capture --output-dir outputs --work-dir work/agent-handoff
```

The shell supplies `KIMI_CODE_SESSION_ID`. If unavailable, pass the host-substituted `${KIMI_SESSION_ID}` with `--session-id`, or ask for the complete ID. Resolve the session in `KIMI_CODE_HOME` (default `~/.kimi-code`), or specify `--home`. Discovery checks for exactly one matching state, compares any matching index entry, and honors deletion markers. Only the selected main agent wire is opened.

Supports state v2 and wire 1.5. Ordinary resumed conversations retain their original append history. User text comes from user-origin context messages and assistant text from sealed loop steps. Compaction summaries, injected messages, tool calls/results and reasoning are excluded. Original pre-compaction text remains available when still present in the wire. Undo counts eligible prompt turns. The reader saves the output position at each ordinary numbered user prompt and removes its entire suffix on undo. A branch-switch undo must agree with its stored base line, branch, count and confirmation. Compaction clears undo anchors while retaining earlier visible history. Fork, clear, steering, cancellation, ambiguous prompt ownership, unsupported branch changes and rollback across compaction stop replay or make the affected range unavailable for undo.

For an active ordinary turn after a matching earlier turn end or verified rollback, capture validates the frozen wire through EOF and omits the entire active turn, including its user message and any already sealed steps. Report `excluded.completedPrefixThroughWireLine`, `activeTurnFirstWireLine` and `activeTurnWireLines` from capture. Their absence means no active-turn truncation. `undoneVisibleMessages` counts discarded visible records. Verification compares the package to this frozen projection. A partial JSON line, overlapping steps or unproven boundary requires a retry from an external terminal after generation stops.

For a Desktop retest, note the exact session ID, submit two distinguishable turns, undo one and repeat its question with a different answer. Capture with the command above plus `--session-id "<ID>"`. Inspect the numbered Conversation files for the surviving answer. Repeat from inside an active turn and check the reported prefix range. Generate metadata and run finalize and verify as directed in SKILL.md. [Upstream undo anchors and compaction boundary](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/packages/agent-core-v2/src/agent/undo/turnUndo.ts) · [Switch triple](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/packages/agent-core-v2/src/wire/tree/fork.ts)

 Slash commands with their own transcript semantics require separate support. Log input limit is 128 MiB.

Follow **Complete the handoff** in the parent SKILL.md. The source is the local wire. The CLI's `kimi export` produces a diagnostic archive, while `/export-md` produces presentation Markdown. Neither is an input to this reader. [Official session guide](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/docs/en/guides/sessions.md) · [Loop event fold](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/packages/agent-core-v2/src/agent/contextMemory/loopEventFold.ts)
