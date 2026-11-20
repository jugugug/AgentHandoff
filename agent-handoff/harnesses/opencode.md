# OpenCode

Use the session ID explicitly supplied by the host or user. Supply the exact database used by this OpenCode instance (on versions providing it, use `opencode debug paths db`). For a user-selected official export, use the ID in its info.id and supply --file. A file alone does not establish that it is the current live chat.

```text
python -X utf8 scripts/export_opencode.py capture --session-id "<ses_ID>" --database "<opencode.db>" --output-dir "<destination>" --work-dir "<scratch>"
python -X utf8 scripts/export_opencode.py capture --session-id "<ses_ID>" --file "<export.json>" --output-dir "<destination>" --work-dir "<scratch>"
```

The first form opens the selected SQLite database read-only in one transaction. It requires the 1.2.0 session/message/part layout. If timestamps tie or the schema differs, use a JSON file produced by `opencode export <ses_ID>` and preserve its original array order. The second reads the JSON file locally. Both require the info/messages export layout and matching session/message ownership for every part. One file represents one text-bearing message. Stored text may include synthetic prompts and summaries. Reverted sessions are rejected. Child sessions, files, tools and reasoning are outside scope. Return to the main skill to finalize.
