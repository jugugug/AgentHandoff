"""Export a separately reviewable PRD from a verified context handoff."""
import argparse
from datetime import datetime, timezone
import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid

from generator import ExportError, digest, json_bytes, read_json, require, verify, write_new

from prd_format import render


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
        require(stored["status"] == "Draft" and stored["extraction"] == data,
                "Approval requires the unchanged reviewed draft.")
        status = "Approved"
    markdown = render(data, manifest, status, generated, source)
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
        record = {"format": 2, "status": status, "generatedAt": generated, "extraction": data}
        raw = json_bytes(record)
        write_new(root / "references/prd.json", raw)
        write_new(root / "references/prd.sha256", (digest(raw) + "\n").encode("ascii"))
        write_new(root / "PRD.md", markdown)
        verify(root, args.snapshot)
        root.rename(dest / name)
    return {"complete": True, "status": status, "prd": str(dest / name / "PRD.md")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    verifying = sys.argv[1:2] == ["verify"]
    if verifying:
        parser.add_argument("--snapshot")
    for field in (("skill-dir",) if verifying else ("skill-dir", "snapshot", "decisions", "output-dir")):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--approved-draft", help="Exact draft directory explicitly approved by the current user")
    try:
        args = parser.parse_args(sys.argv[2:] if verifying else None)
        if verifying:
            result = verify(args.skill_dir, args.snapshot)
            require(result.get("prdVerified"), "Expected a PRD package.")
        else:
            result = export(args)
        print(json.dumps(result, ensure_ascii=False))
    except (ExportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"PRD export failed: {exc}\n")
