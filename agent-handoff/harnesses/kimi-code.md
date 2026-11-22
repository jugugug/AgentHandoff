# Kimi Code

From the active Kimi Code shell run:

```text
python -X utf8 scripts/export_kimi.py capture --output-dir outputs --work-dir work/agent-handoff
```

The shell supplies `KIMI_CODE_SESSION_ID`. If unavailable, pass the host-substituted `${KIMI_SESSION_ID}` with `--session-id`, or ask for the complete ID. Resolve the session in `KIMI_CODE_HOME` (default `~/.kimi-code`), or specify `--home`. Discovery checks for exactly one matching state, compares any matching index entry, and honors deletion markers. Only the selected main agent wire is opened.

Supports state v2 and wire 1.5. Ordinary resumed conversations retain their original append history. User text comes from user-origin context messages and assistant text from sealed loop steps. Compaction summaries, injected messages, tool calls/results and reasoning are excluded. Original pre-compaction text remains available when still present in the wire. Forks, undo/clear, unsupported prompt origins and unfinished assistant steps stop capture. If the wire is incomplete, retry after the writer closes the step. Slash commands with their own transcript semantics require separate support. Log input limit is 128 MiB.

Follow **Complete the handoff** in the parent SKILL.md. The source is the local wire. The CLI's `kimi export` produces a diagnostic archive, while `/export-md` produces presentation Markdown. Neither is an input to this reader. [Official session guide](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/docs/en/guides/sessions.md) · [Loop event fold](https://github.com/MoonshotAI/kimi-code/blob/e12cad1a4b9b3e7befbb0703a3b8b68a5c6e9fe5/packages/agent-core-v2/src/agent/contextMemory/loopEventFold.ts)
