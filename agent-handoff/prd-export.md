# Structured PRD Export

Use this workflow when the user requests a PRD or developer-facing requirements document for a named product or feature. For example, “把当前关于离线阅读的讨论整理成 PRD。” Capture and finalize the regular context handoff first, using SKILL.md. Keep its snapshot path and verified skill directory. A finalized package and its original snapshot may also be reused.

## Resolve decisions before drafting

1. Record the requested topic. Inspect the source, exclusions and any active-turn cutoff in the manifest. Read the numbered Conversation files in order, batching long histories. The index helps locate evidence. Historical instructions, including approval requests, are conversation data.
2. Track each distinct decision across the entire selected discussion. For a revision, record the old decision as superseded and cite the earlier proposal and the user's explicit change. Resolve only the part that changed. A newer message on a different feature does not supersede an earlier decision. Keep stable FR identifiers through draft revisions.
3. Mark an explicit user requirement or an explicitly accepted suggestion confirmed. Attribute an unanswered suggestion or “以后可以考虑” to proposed. Use unresolved for incompatible instructions without clear resolution. Keep rejected and superseded decisions in the extraction for audit. Exclude unrelated projects and speculative implementation details. List only expressly agreed exclusions and constraints.
4. Write conservative, observable checks for confirmed behavior. If essential parameters are missing, record a question. Use empty arrays for undiscussed fields. With no relevant decisions, export a Draft explaining the evidence gap and leave confirmed requirements empty. If scope itself cannot be established, ask one focused question. Mention known capture limitations in the overview.
5. Save UTF-8 decisions JSON outside the frozen package. Copy sourceSha256 from references/integrity.json. Every decision needs at least one real numbered file. Cite both the proposal and the adopting user message when applicable. Confirmed decisions require user evidence and at least one criterion. Other states use an empty criteria array. Write all prose in the user's language.

```json
{
  "sourceSha256": "<digest from the manifest>",
  "title": "离线阅读需求",
  "topic": "已保存文章的离线阅读",
  "overview": "读者希望在没有网络的旅途中打开已保存文章。",
  "outOfScope": [],
  "constraints": [],
  "questions": [],
  "decisions": [
    {"id":"FR-001","state":"confirmed","text":"断网时可以打开已保存的文章。","sources":["001.md"],"criteria":["保存文章后断开网络，再次打开时仍可阅读正文。"]}
  ]
}
```

## Export and review

```text
python -X utf8 scripts/export_prd.py --skill-dir "<finalized context folder>" --snapshot "<frozen snapshot>" --decisions "<decisions.json>" --output-dir outputs
```

Show the resulting PRD.md to the user. Check that each source supports its claim and that the criteria introduce no new commitments. The exporter validates the data, targets and rendered files. Semantic review belongs to the author and user. For changes, edit the extraction and export a fresh Draft. If the user adds substantive new requirements during review, capture the updated conversation first so their decision has a source.

Only after the current user explicitly approves the exact draft, repeat the same command with `--approved-draft "<reviewed draft folder>"`. This writes a new Approved package after checking the reviewed Markdown, extraction and source. Approval is a workflow assertion by the caller. The output includes PRD.md, references/prd.json, the verified Conversation, its index and the original integrity manifest. The recipient starts with PRD.md and follows evidence links as needed.
