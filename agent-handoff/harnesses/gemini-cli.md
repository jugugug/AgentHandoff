# Gemini CLI

## Select the main session

For Gemini CLI 0.70.0, use its native recording. Supply the full UUID from trusted invocation metadata or the user. A hook that launches capture can pass its official `GEMINI_SESSION_ID` as `--session-id`. An ordinary Skill shell has no guaranteed current UUID. If the host does not supply it, ask for the **Session ID** shown by `/stats session` in the intended chat. For a headless run the caller can use the `session_id` from that run's JSON output. An inherited variable, project directory, short ID or most recent file alone cannot identify the invoking conversation.

Run the matching command from the Skill directory (or use an absolute script path).

```text
python -X utf8 scripts/export_gemini.py capture --session-id "<full UUID>" --output-dir "<destination>" --work-dir "<scratch>"
python -X utf8 scripts/export_gemini.py capture --jsonl "<explicit main-session.jsonl>" --output-dir "<destination>" --work-dir "<scratch>"
python -X utf8 scripts/export_gemini.py capture --file "<chat-share.json>" --output-dir "<destination>" --work-dir "<scratch>"
```

With an ID, the reader searches the Gemini runtime's `tmp/<project>/chats/` directories for candidate filenames and verifies the full ID in the recording. Exactly one matching main log is required. It respects `GEMINI_CLI_HOME` and the Seatbelt runtime location. Use an explicit JSONL path for a copied, renamed or otherwise undiscoverable recording. The file's header identifies the selected session. Nested subagent logs are outside scope.

The last form accepts an existing JSON array produced by the interactive `/chat share <new-local-path.json>` command. Its source identifier is a file hash. Use native capture for a live session when possible.

## Capture and fidelity

The native reader fixes a byte boundary, checks the same file and prefix twice, and requires a complete final record. New appends after that boundary belong to a later export. If the file was replaced, edited or caught mid-record, retry after the writer finishes. On an unsupported format or repeated failure, report the diagnostic and stop.

The snapshot represents the effective recorded history after message revisions, patches, removal, reordering, rewind and checkpoint processing. It uses each message's stored `content`. Source positions refer to this replayed sequence. Rewound or superseded records are outside the selected history. Independent repeated messages, multiple parts, empty strings, whitespace and Unicode retain their order and exact decoded text.

The reader counts and excludes status messages, tool calls and results, thoughts, media, alternate `displayContent` and whole synthetic user tool-response turns (including companion text). User-role text parts wholly wrapped in the recorder's `<session_context>` or `<hook_context>` delimiters are counted as internal context. Literal user text using those exact wrappers receives the same treatment. Other stored role text can include generated prompts or compression summaries. Source logs carry no verified client version or guarantee of complete pre-compaction history.

## Finish with grounded navigation

Use only the returned numbered Conversation files to write navigation. Keep tool output small: process the files once in manageable batches, note each filename and its specific question, decision or answer, then assemble Summary and Index from those notes. Extract a bounded section of a long file when needed and continue at the next unread section. Keep raw JSONL, thought blocks and tool payloads out of model context. If the available budget prevents meaningful navigation, report the pending directory and resume from the frozen files later.

Return to the main Skill for finalize and verify. During normal export, report incompatibilities directly; creating a replacement parser or editing the installed Skill requires a separate development request.
