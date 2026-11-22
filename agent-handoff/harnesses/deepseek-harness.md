# DeepSeek Harness (DSH)

From a DSH terminal with a trusted `DSH_SESSION_ID`, run:

```text
python -X utf8 scripts/export_dsh.py capture --output-dir outputs --work-dir work/agent-handoff
```

If the shell does not carry the ID, ask for it and pass `--session-id "<exact ID>"`. Lookup searches project directories in `DSH_HOME/sessions` (default `~/.dsh/sessions`). Set `--sessions-dir "<provider root>"` for a custom JSONL provider, or `--file "<selected log>"` for explicit selection. Automatic shell-ID capture checks the header workspace against the current directory. If the shell moved, pass the original directory with `--workspace`. File mode also checks the header against the trusted ID.

Supports root format v4 JSONL and multi-frame JSONL.zstd. Compressed capture requires Python 3.14+ or the optional `backports.zstd` library on earlier Python versions. Input and decoded limits are both 128 MiB. Partial lines, truncated frames, unknown required events, newer generations on discovery, seeded/fork/child sessions and surface replacements stop capture. For an older session use a v4 successor previously produced by the official client. The reader never initiates migration.

Committed user/model append events supply text. Inbox and stream duplicates, failed attempts, internal prompts, tool payloads, reasoning and compaction metadata stay outside Conversation. Compaction that rewrites the surface stops capture. The official read handle requires a mounted in-process persistence service. This standalone reader accesses only its JSONL provider; SQLite and custom backends require another adapter. Finish in the parent SKILL.md. [Persistence and read handles](https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/packages/session/session-persistence/README.md) · [Surface semantics](https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/packages/core/session/README.md) · [Upstream web round-trip recording](https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/snapshots/web/fresh-round-trip/session.v4.jsonl)
