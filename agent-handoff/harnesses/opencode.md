# OpenCode

Use the session ID in the invoking host's trusted session context. If the host does not supply one, ask the user to copy the ID from the intended chat (the TUI action is `session.copy.id`). Never infer it from a workspace, process list, active-session list or last-used timestamp. For a user-selected JSON file, use its `info.id` to identify that file. Every route checks the selected ID against the source.

## Capture

Run the first command from the source project with access to its normal OpenCode environment. Substitute actual paths for the placeholders.

```text
python -X utf8 scripts/export_opencode.py capture --session-id "<ses_ID>" --output-dir "<destination>" --work-dir "<scratch>"
```

Use `--cli "<executable>"` to select a specific installation. Otherwise the reader searches PATH, then on Windows checks `%LOCALAPPDATA%\Programs\ai.opencode.desktop\resources\opencode-cli.exe`. It runs the installed CLI's version command followed by the official export command for that major version. OpenCode may require normal access to its service and logs.

| Source | Supported path |
|---|---|
| 2.x CLI (tested at 2.3.2) | `opencode session export <ses_ID>` |
| 1.x CLI (tested at 1.2.0) | `opencode export <ses_ID>` |
| Existing official JSON from either layout | Append `--file "<export.json>"` to the capture command |
| Legacy 1.x SQLite | Append `--database "<opencode.db>"` for a single read-only transaction |

CLI capture directs stdout to a temporary binary file and parses UTF-8 before publishing a snapshot. This avoids PowerShell text pipelines. If a saved export fails to decode or parse, capture again through the CLI. For a 2.x or mixed-generation SQLite database use the official export; the legacy query cannot establish the projected message sequence. With tied timestamps in a legacy database, use the array order in an official export.

## Scope

In the 1.x layout each message has `info` and `parts`; part ownership must match. In the 2.3.2 layout a user record supplies top-level `text` and an assistant record supplies typed `content` blocks. Copy only assistant blocks of type `text`. Keep each parsed string, including empty strings, in its original message and part position. One Conversation file represents one text-bearing record. A record with no text blocks produces no file.

The 2.x exclusions count reasoning and tool blocks, idle and system records, assistant records without text, and attached user file/agent references. Block and record counts measure different things. The user/assistant counts printed by capture are text-bearing messages. Unsupported record or block layouts fail capture. The official export determines the available history, including any upstream projection or compaction.

Return to the main Skill for Summary, Index, finalize and verify. Ground navigation solely in the numbered files from this capture. Report later test or export results separately at delivery.
