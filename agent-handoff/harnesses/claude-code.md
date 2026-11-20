# Claude Code

Use the UUID substituted into the main SKILL.md by Claude Code, or a user-supplied exact UUID if substitution is unavailable. Use the source project's directory. The Python environment needs Anthropic's claude-agent-sdk with get_session_messages. Install in a project or isolated environment if needed.

```text
python -X utf8 scripts/export_claude_code.py capture --session-id "<UUID>" --directory "<source project>" --output-dir "<destination>" --work-dir "<scratch>"
```

The official SDK reads the selected local session, resolves its conversation chain and filters visible messages. AgentHandoff records supported text blocks in the returned order, one file per text-bearing message. Counts describe the SDK result. The SDK may omit internal records, malformed records, tool results or other branches before capture can count them. Child transcripts are outside scope. An empty result can mean missing access, no persisted history or no visible text. Return to the main skill to finalize.
