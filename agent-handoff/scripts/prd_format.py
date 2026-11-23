"""PRD format 2. Call after verifying the conversation manifest and its files."""
from datetime import datetime
import hashlib
import html
import json
from pathlib import Path
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


FIELDS = {"sourceSha256", "title", "topic", "overview", "outOfScope", "constraints", "questions", "decisions"}
STATES = {"confirmed", "proposed", "unresolved", "rejected", "superseded"}


def line(value):
    require(isinstance(value, str) and value.strip() and value.splitlines() == [value],
            "Expected nonempty single-line text.")
    return re.sub(r"([\\`*_\[\]<>#!|~])", r"\\\1", html.escape(value, quote=False))


def items(values):
    require(isinstance(values, list), "Expected an array.")
    return [line(value) for value in values]


def render(data, manifest, status, generated, root):
    require(isinstance(data, dict) and set(data) == FIELDS, "Invalid PRD fields.")
    require(data["sourceSha256"] == manifest["sourceSha256"], "Decision extraction belongs to another snapshot.")
    files = {Path(t["file"]).name: t for t in manifest["turns"]}
    cache = {}
    scope, requirements, criteria = [], [], []
    questions = items(data["questions"])
    seen = set()
    require(isinstance(data["decisions"], list), "Expected decision array.")
    for decision in data["decisions"]:
        require(set(decision) == {"id", "state", "text", "evidence", "criteria"}, "Invalid decision fields.")
        rid, state = decision["id"], decision["state"]
        require(re.fullmatch(r"FR-[0-9]{3,}", rid) and rid not in seen, "Invalid or duplicate requirement ID.")
        seen.add(rid)
        require(state in STATES, "Unknown decision state.")
        refs = decision["evidence"]
        require(isinstance(refs, list) and refs, "Each decision needs anchored evidence.")
        labels = []
        user_decision = False
        for ref in refs:
            require(isinstance(ref, dict) and set(ref) == {"file", "messageId", "itemPosition", "partPosition",
                    "role", "start", "quote", "relation"}, "Invalid evidence fields.")
            filename = ref["file"]
            require(isinstance(filename, str) and filename in files, "Unknown evidence file.")
            require(isinstance(ref["quote"], str) and ref["quote"].strip(), "Empty evidence quote.")
            require(all(type(ref[k]) is int for k in ("itemPosition", "partPosition", "start")) and
                    ref["start"] >= 0, "Invalid evidence coordinates.")
            require(ref["relation"] in {"proposal", "request", "confirmation", "revision", "rejection", "context"},
                    "Unknown evidence relation.")
            turn = files[filename]
            spans = [span for span in turn["spans"] if all(span[k] == ref[k] for k in
                     ("messageId", "itemPosition", "partPosition", "role"))]
            require(len(spans) == 1, "Evidence must identify one exact role and message part.")
            span = spans[0]
            quote = ref["quote"].encode("utf8")
            start = ref["start"]
            require(start + len(quote) <= span["length"], "Evidence extends beyond its part.")
            if filename not in cache:
                cache[filename] = (root / turn["file"]).read_bytes()
            offset = span["offset"] + start
            require(cache[filename][offset:offset + len(quote)] == quote, "Evidence quote differs from source.")
            user_decision |= ref["role"] == "user" and ref["relation"] in {"request", "confirmation", "revision"}
            labels.append(f"[{filename} · {ref['role']} · byte {offset}]({turn['file']})")
        links = " ".join(labels)
        text = line(decision["text"])
        checks = items(decision["criteria"])
        if state == "confirmed":
            require(checks and user_decision, "Confirmed requirements need user evidence and criteria.")
            scope.append(rid + " " + text)
            requirements.append(f"**{rid}** {text} {links}")
            criteria.extend(f"**{rid}** {check}" for check in checks)
        else:
            require(not checks, "Only confirmed decisions have acceptance criteria.")
            if state in {"proposed", "unresolved"}:
                questions.append(f"{state} · {text} {links}")
    output = [f"# {line(data['title'])}", "", f"Status: {status}", "", f"Generated at: {generated}", "",
              f"Source snapshot: `{manifest['sourceSha256']}`", "", "## Overview", "",
              line(data["topic"]), "", line(data["overview"]), "", "## Scope"]
    for heading, entries in [("### In Scope", scope), ("### Out of Scope", items(data["outOfScope"])),
                             ("## Functional Requirements", requirements), ("## Acceptance Criteria", criteria),
                             ("## Constraints", items(data["constraints"])), ("## Open Questions", questions)]:
        output.extend(["", heading, ""])
        output.extend("- " + entry for entry in entries)
    return ("\n".join(output) + "\n").encode("utf8")


def verify_files(root, manifest):
    raw = (root / "references/prd.json").read_bytes()
    record = json.loads(raw)
    require(isinstance(record, dict) and type(record.get("format")) is int and record["format"] == 2,
            "Strict PRD verification requires format 2. Re-extract legacy decisions with anchored evidence.")
    require(set(record) == {"format", "status", "generatedAt", "extraction"}, "Invalid PRD record.")
    require(record["status"] in {"Draft", "Approved"}, "Invalid review status.")
    require(datetime.fromisoformat(record["generatedAt"]).tzinfo is not None, "Invalid PRD timestamp.")
    require((root / "references/prd.sha256").read_text(encoding="ascii").strip() == hashlib.sha256(raw).hexdigest(),
            "Structured PRD checksum mismatch.")
    expected = render(record["extraction"], manifest, record["status"], record["generatedAt"], root)
    require((root / "PRD.md").read_bytes() == expected, "PRD Markdown differs from structured data.")
    return {"contextVerified": True, "prdVerified": True, "reviewStatus": record["status"]}
