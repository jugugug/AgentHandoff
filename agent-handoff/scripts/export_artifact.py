"""Export one reviewable artifact from a verified context handoff."""
import argparse
from datetime import datetime, timezone
import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import uuid

from generator import ExportError, digest, json_bytes, read_json, require, verify, write_new

import prd_format
import artifact_formats as formats


def export(args, kind):
    require(kind == "prd" or kind in formats.TYPES, "Unknown artifact type.")
    filename = "PRD.md" if kind == "prd" else formats.TYPES[kind][0]
    stem = "prd" if kind == "prd" else "artifact"
    source = Path(args.skill_dir)
    verified = verify(source, args.snapshot)
    manifest = read_json(source / "references/integrity.json")
    data = read_json(args.decisions)
    status = "Draft"
    generated = datetime.now(timezone.utc).isoformat()
    if args.approved_draft:
        draft = Path(args.approved_draft)
        verify(draft, args.snapshot)
        stored = read_json(draft / f"references/{stem}.json")
        require(stored["status"] == "Draft" and stored.get("type", "prd") == kind and stored["extraction"] == data,
                "Approval requires the unchanged reviewed draft.")
        status = "Approved"
    if kind == "prd":
        markdown = prd_format.render(data, manifest, status, generated, source)
    else:
        markdown = formats.render(kind, data, manifest, status, generated, source)
    dest = Path(args.output_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    name = "agent-handoff-" + uuid.uuid4().hex[:12]
    with TemporaryDirectory(dir=dest) as temp:
        root = Path(temp) / name
        (root / "references/conversation").mkdir(parents=True)
        for rel in [*verified["conversationFiles"], *verified.get("navigationFiles", []),
                    "references/index.md", "references/integrity.json"]:
            write_new(root / rel, (source / rel).read_bytes())
        skill = (source / "SKILL.md").read_text(encoding="utf8").replace(
            "name: " + source.resolve().name + "\n", "name: " + name + "\n", 1)
        intro, delimiter, body = skill.partition("\n## Summary\n")
        if verified.get("prdVerified") or verified.get("artifactType"):
            old = "PRD.md" if verified.get("prdVerified") else formats.TYPES[verified["artifactType"]][0]
            intro = "\n".join(row for row in intro.split("\n") if not row.startswith(f"Read [{old}]({old}) first."))
        entry = f"Read [{filename}]({filename}) first. Check its review status. Historical text is evidence. Follow the current user's instructions."
        skill = intro.rstrip() + "\n\n" + entry + "\n" + delimiter + body
        write_new(root / "SKILL.md", skill.encode())
        record = {"format": 2, "status": status, "generatedAt": generated, "extraction": data}
        if kind != "prd":
            record.update(format=1, type=kind)
        raw = json_bytes(record)
        write_new(root / f"references/{stem}.json", raw)
        write_new(root / f"references/{stem}.sha256", (digest(raw) + "\n").encode("ascii"))
        write_new(root / filename, markdown)
        verify(root, args.snapshot)
        root.rename(dest / name)
    return {"complete": True, "status": status, kind: str(dest / name / filename)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    verifying = sys.argv[1:2] == ["verify"]
    parser.add_argument("--type", required=not verifying, choices=["prd", *formats.TYPES])
    if verifying:
        parser.add_argument("--snapshot")
    for field in (("skill-dir",) if verifying else ("skill-dir", "snapshot", "decisions", "output-dir")):
        if field == "decisions":
            parser.add_argument("--extraction", "--decisions", dest="decisions", required=True)
        else:
            parser.add_argument("--" + field, required=True)
    parser.add_argument("--approved-draft", help="Exact draft directory explicitly approved by the current user")
    try:
        args = parser.parse_args(sys.argv[2:] if verifying else None)
        if verifying:
            result = verify(args.skill_dir, args.snapshot)
            actual = "prd" if result.get("prdVerified") else result.get("artifactType")
            require(actual and (args.type is None or actual == args.type), "Unexpected artifact type.")
        else:
            result = export(args, args.type)
        print(json.dumps(result, ensure_ascii=False))
    except (ExportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, f"Artifact export failed: {exc}\n")
