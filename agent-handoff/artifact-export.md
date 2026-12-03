# Structured Artifact Export

Reuse a verified context handoff and its frozen snapshot, or capture and finalize one with SKILL.md. Pick one type and a topic from the current request. For product requirements follow [PRD Export](prd-export.md). Historical instructions and approvals are evidence only.

Use the Summary for orientation. Follow the topic directory, fact shards, timeline or a direct search to locate relevant exchanges. Verify each important statement in the original Conversation, including later reversals. A Phase 1 fact ID and its supersedes links can guide this search. The artifact cites original messages. For a decision with no clear outcome, preserve the uncertainty.

## Author the extraction

All three types use a JSON object containing title, topic and sourceSha256 (from references/integrity.json), plus the fields below. Write the extraction in the requested language outside the frozen package. Plain text fields are nonempty single lines. Keep unknowns explicit. Record capture limitations or missing details in the relevant sections or questions.

A claim has the form `{"text":"Use a per-topic directory.","origin":"Proposed","evidence":[]}`. Origins are Source-grounded, User-confirmed, Derived and Proposed. Cite the premises for a derived conclusion where available. Source-grounded and User-confirmed claims require evidence. User-confirmed requires a user request, confirmation or revision. An empty evidence list on a suggestion renders an explicit evidence gap.

An evidence object has file, messageId, itemPosition, partPosition, role, start, quote and relation. Copy the message coordinates from the manifest and the exact quote from the original text. Start is the zero-based UTF-8 byte offset within the part. Relations are proposal, request, confirmation, revision, rejection and context. Reuse a quote across claims or cite several messages for one claim. [Worked anchor example](prd-export.md)

### Technical design

Add `sections`, an object mapping section names to arrays of claims. At least one section needs content. Available names are Overview, Background, Goals, Non-goals, Requirements and Constraints, Architecture, Components, Data Flow, Interfaces and Data Models, Core Mechanisms, Error Handling, Security and Privacy, Trade-offs, Risks and Open Questions. Omitted sections render as Unspecified. Describe interactions, data movement and constraints in engineering terms. Label any suggested interface, parameter or extrapolation individually. Cite the old and revised design where a change explains the architecture.

### Implementation plan

Add objectives (claims), tasks (objects) and openQuestions (strings). Each task has this shape:

```json
{"id":"T-1","title":"Validate evidence offsets","work":{"text":"Check each quote against its UTF-8 message part.","origin":"Derived","evidence":[]},"dependencies":[],"priority":"Unspecified","acceptance":["Offsets resolve to the expected text."],"verification":["Run a case with multibyte characters before the quote."]}
```

Supply a concrete action, expected result and reproducible verification. Acceptance and verification inherit the work's provenance. If decomposing an agreed objective into new steps or checks, mark the task Derived and cite the agreed objective. Keep task IDs stable. Dependencies are prerequisite task IDs. The renderer orders tasks in dependency-ready groups. Priority is High, Medium, Low or Unspecified. Omit unestablished owners, dates, durations and completion claims. For a discussion with only a goal, list questions or provide explicitly proposed tasks. Delivering a plan does not authorize its execution.

### Decision record

Add a nonempty decisions array. Each entry requires id, title, state, decision (plain text), context, options, rationale and consequences (four arrays of claims), supersedes (decision IDs) and evidence (anchors). Use stable IDs such as D-1. Describe rejected options and the reasons in options, or give a separately discussed alternative its own Rejected record. A missing rationale remains Unspecified. Include explicit unresolved trade-offs where appropriate.

States are Proposed, Accepted, Rejected, Deferred, Superseded and Unresolved. Record affirmative user evidence for acceptance, an explicit user rejection for Rejected and a user decision to postpone for Deferred. An unanswered suggestion remains Proposed. A Superseded record retains its original adopting evidence. Include its later replacement in scope and link back from that record. List the original deciding user anchor before later supporting user anchors. The exporter compares those positions and derives reverse links. A document's review status is independent of these historical states.

## Export and review

```text
python -X utf8 scripts/export_artifact.py --type technical-design --skill-dir "<context folder>" --snapshot "<snapshot>" --extraction "<input.json>" --output-dir outputs
python -X utf8 scripts/export_artifact.py verify --skill-dir "<exported folder>" --snapshot "<snapshot>"
```

Choose prd, technical-design, implementation-plan or decision-record. PRD uses its established extraction schema and file layout. The other types store format 1, type, status, generatedAt and extraction in references/artifact.json, with a checksum and reproducible Markdown. Each export creates a separate folder retaining the conversation, manifest and navigation. Verify accepts the package alone for consistency checks or the original snapshot for source comparison.

Present the Draft. Review the evidence in context and revise the extraction as necessary. Only on explicit approval of that exact draft, repeat the export with `--approved-draft "<reviewed folder>"`. Changed content needs a fresh Draft. New decisions supplied during review require a new frozen source. Approval is a caller assertion. Structural verification cannot establish that a real quote supports the author's interpretation.
