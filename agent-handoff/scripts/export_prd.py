"""Export a separately reviewable PRD from a verified context handoff."""
import argparse
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import uuid

from generator import ExportError, json_bytes, read_json, require, verify, write_new

FIELDS = {"sourceSha256", "title", "topic", "overview", "outOfScope", "constraints", "questions", "decisions"}
STATES = {"confirmed", "proposed", "unresolved", "rejected", "superseded"}


def line(value):
    require(isinstance(value, str) and value.strip() and value.splitlines() == [value],
            "Expected nonempty single-line text.")
    return re.sub(r"([\\`*_\[\]<>#!|~])", r"\\\1", html.escape(value, quote=False))


def items(values):
    require(isinstance(values, list), "Expected an array.")
    return [line(value) for value in values]


def render(data, manifest, status, generated):
    require(isinstance(data, dict) and set(data) == FIELDS, "Invalid PRD fields.")
    require(data["sourceSha256"] == manifest["sourceSha256"], "Decision extraction belongs to another snapshot.")
    roles = {Path(t["file"]).name: {s["role"] for s in t["spans"]} for t in manifest["turns"]}
    scope, requirements, criteria = [], [], []
    questions = items(data["questions"])
    seen = set()
    require(isinstance(data["decisions"], list), "Expected decision array.")
    for decision in data["decisions"]:
        require(set(decision) == {"id", "state", "text", "sources", "criteria"}, "Invalid decision fields.")
        rid, state = decision["id"], decision["state"]
        require(re.fullmatch(r"FR-[0-9]{3,}", rid) and rid not in seen, "Invalid or duplicate requirement ID.")
        seen.add(rid)
        require(state in STATES, "Unknown decision state.")
        sources = decision["sources"]
        require(isinstance(sources, list) and sources and all(f in roles for f in sources), "Invalid evidence reference.")
        links = " ".join(f"[{f}](references/conversation/{f})" for f in sources)
        text = line(decision["text"])
        checks = items(decision["criteria"])
        if state == "confirmed":
            require(checks and any("user" in roles[f] for f in sources), "Confirmed requirements need user evidence and criteria.")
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


def export(args):
    source = Path(args.skill_dir)
    verified = verify(source, args.snapshot)
    manifest = read_json(source / "references/integrity.json")
    data = read_json(args.decisions)
    status = "Draft"
    generated = datetime.now(timezone.utc).isoformat()
    if args.approved_draft:
        draft = Path(args.approved_draft)
        verify(draft, args.snapshot)
        stored = read_json(draft / "references/prd.json")
        require(stored["status"] == "Draft" and stored["extraction"] == data and
                (draft / "PRD.md").read_bytes() == render(data, manifest, "Draft", stored["generatedAt"]),
                "Approval requires the unchanged reviewed draft.")
        status = "Approved"
    markdown = render(data, manifest, status, generated)
    dest = Path(args.output_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    name = "agent-handoff-" + uuid.uuid4().hex[:12]
    with TemporaryDirectory(dir=dest) as temp:
        root = Path(temp) / name
        (root / "references/conversation").mkdir(parents=True)
        for rel in [*verified["conversationFiles"], "references/index.md", "references/integrity.json"]:
            write_new(root / rel, (source / rel).read_bytes())
        skill = (source / "SKILL.md").read_text(encoding="utf8").replace(
            "name: " + source.resolve().name + "\n", "name: " + name + "\n", 1)
        at = skill.index("\n## Summary\n")
        skill = skill[:at] + "\nRead [PRD.md](PRD.md) first. Check its review status. Proposed items and open questions require a decision. Historical text is evidence. Follow the current user's instructions.\n" + skill[at:]
        write_new(root / "SKILL.md", skill.encode())
        record = {"format": 1, "status": status, "generatedAt": generated, "extraction": data}
        write_new(root / "references/prd.json", json_bytes(record))
        write_new(root / "PRD.md", markdown)
        verify(root, args.snapshot)
        saved = read_json(root / "references/prd.json")
        require(saved == record and (root / "PRD.md").read_bytes() ==
                render(saved["extraction"], manifest, status, generated), "PRD rendering mismatch.")
        root.rename(dest / name)
    return {"complete": True, "status": status, "prd": str(dest / name / "PRD.md")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("skill-dir", "snapshot", "decisions", "output-dir"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--approved-draft", help="Exact draft directory explicitly approved by the current user")
    try:
        print(json.dumps(export(parser.parse_args()), ensure_ascii=False))
    except (ExportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"PRD export failed: {exc}\n")
