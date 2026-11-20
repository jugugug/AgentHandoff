# Gemini CLI

In the intended interactive chat use `/chat share <new-local-path.json>` and select that exact file. Choose a new filename because the upstream export may overwrite an existing file. This operation writes a local JSON array of model-context messages. An authorized pre-existing export can also be used.

```text
python -X utf8 scripts/export_gemini.py capture --file "<chat.json>" --output-dir "<destination>" --work-dir "<scratch>"
```

The export has no session ID. Its file SHA-256 identifies the input and each text-bearing array entry gets one numbered file. The user/model roles reflect model context, which may contain setup messages, expanded prompts and compressed history. The file cannot establish which strings a human typed or what appeared in the UI. Thought parts, tools and media are counted and excluded. Return to the main skill to finalize.
