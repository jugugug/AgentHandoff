# Codex

Run inside the source Codex shell with its CODEX_THREAD_ID and access to its Codex state directory. The local App Server reads that exact thread with includeTurns=true. Capture includes user text parts and assistant messages including commentary. Source turn order and item boundaries are retained. Known non-message items and non-text inputs are counted. Later or unavailable history is outside the snapshot.

```text
python -X utf8 scripts/export_codex_conversation.py capture --output-dir "<destination>" --work-dir "<scratch>"
```

Use --codex for a custom executable path and --timeout for a slow App Server. If access is denied, use the host's normal permission flow. Return to the main skill to finalize.
