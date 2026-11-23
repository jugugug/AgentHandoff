# MiMo Code

Use this guide in Xiaomi's standalone `mimo` harness or MiMo Desktop. Supply the exact session ID from the host or ask the user for it. A model name or workspace directory alone cannot select the session.

```text
python -X utf8 scripts/export_mimo.py capture --session-id "<session ID>" --output-dir outputs --work-dir work/agent-handoff
```

Reads `MIMOCODE_DB` or `mimocode.db` under `MIMOCODE_HOME/data`, then the platform's XDG data location (`~/.local/share/mimocode` by default when no MiMo home is configured). An absolute database override is supported. For channel-specific filenames use `--database "<path>"`. The reader checks the MiMo schema, uses a read-only transaction and selects main-agent messages by exact session ID. Messages are ordered by creation time then ID and parts by ID. Standalone MiMo Code uses the 0.1.x schema tested with release 0.1.17. Read-only inspection of a real Desktop session tagged `desktop-75e1ed0` confirmed compatible fields and message parts. Desktop tags must contain 7–40 hexadecimal digits after `desktop-`. Each build still requires compatible tables, message formats and a session satisfying the safety checks below. Future Desktop builds require separate validation.

Exports recorded user and assistant text. Tool/reasoning, synthetic or ignored parts, summaries, checkpoints and machine-authored turns are excluded. Memory files, reconstruction output and prefix snapshots do not supply missing original text. Inherited history, reverted sessions and child sessions stop capture. A successful capture continues with **Complete the handoff** in SKILL.md. [Official session schema](https://github.com/XiaomiMiMo/MiMo-Code/blob/2c76c13c85ef41fe206f9a54d1d0e9da97319cfb/packages/cli/src/session/session.sql.ts) · [Message reader](https://github.com/XiaomiMiMo/MiMo-Code/blob/2c76c13c85ef41fe206f9a54d1d0e9da97319cfb/packages/cli/src/session/message-v2.ts) · [Checkpoint writer](https://github.com/XiaomiMiMo/MiMo-Code/blob/2c76c13c85ef41fe206f9a54d1d0e9da97319cfb/packages/cli/src/session/checkpoint.ts)
