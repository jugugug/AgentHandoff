"""Human-readable, evidence-linked views of three independent extraction schemas."""
from graphlib import TopologicalSorter
from pathlib import Path
import re

from artifact_evidence import evidence_offset, items, line, require

DESIGN = ("Overview", "Background", "Goals", "Non-goals", "Requirements and Constraints",
          "Architecture", "Components", "Data Flow", "Interfaces and Data Models", "Core Mechanisms",
          "Error Handling", "Security and Privacy", "Trade-offs", "Risks", "Open Questions")
ORIGINS = {"Source-grounded", "User-confirmed", "Derived", "Proposed"}
ACCEPT = {"confirmation", "request", "revision"}


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), "Expected fields: " + names)


def array(value):
    require(isinstance(value, list), "Expected array.")
    return value


def identifier(value, seen):
    require(isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9]*-[0-9]+", value)
            and value not in seen, "Invalid or duplicate ID.")
    seen.add(value)
    return value


class Evidence:
    def __init__(self, root, manifest):
        self.root = root
        self.files = {Path(t["file"]).name: t for t in manifest["turns"]}
        self.order = {name: i for i, name in enumerate(self.files)}
        self.cache = {}

    def links(self, refs):
        links = []
        for r in array(refs):
            offset = evidence_offset(r, self.files, self.root, self.cache)
            name = r["file"]
            links.append(f"[{name} · {r['role']} · byte {offset}]({self.files[name]['file']})")
        return " ".join(links) or "No direct evidence."

    def claim(self, c):
        fields(c, "text origin evidence")
        origin = c["origin"]
        require(origin in ORIGINS, "Unknown provenance.")
        refs = c["evidence"]
        links = self.links(refs)
        if origin in {"Source-grounded", "User-confirmed"}:
            require(refs, "Grounded claims need evidence.")
        if origin == "User-confirmed":
            require(user_evidence(refs, ACCEPT), "Confirmation requires user evidence.")
        return f"**{origin}** — {line(c['text'])} {links}"


def user_evidence(refs, relations):
    return any(r["role"] == "user" and r["relation"] in relations for r in refs)


def bullets(lines):
    return ["- " + v for v in lines] or ["Unspecified."]


def claims(rows, ev):
    return bullets(ev.claim(row) for row in array(rows))


def design(d, ev):
    fields(d, "title topic sourceSha256 sections")
    sections = d["sections"]
    require(isinstance(sections, dict) and sections and sections.keys() <= set(DESIGN)
            and any(sections.values()), "Expected nonempty design sections.")
    out = []
    for name in DESIGN:
        out.extend(["", "## " + name, "", *claims(sections.get(name, []), ev)])
    return out


def plan(d, ev):
    fields(d, "title topic sourceSha256 objectives tasks openQuestions")
    out = ["", "## Objectives", "", *claims(d["objectives"], ev), "", "## Tasks"]
    tasks = array(d["tasks"])
    require(tasks or d["openQuestions"], "Missing tasks or open questions.")
    ids, deps = set(), {}
    for t in tasks:
        fields(t, "id title work dependencies priority acceptance verification")
        tid = identifier(t["id"], ids)
        dependencies = array(t["dependencies"])
        require(len(set(dependencies)) == len(dependencies) and tid not in dependencies, "Invalid dependencies.")
        deps[tid] = dependencies
        acceptance, verification = items(t["acceptance"]), items(t["verification"])
        require(acceptance and verification, "Tasks require acceptance criteria and verification steps.")
        require(t["priority"] in {"High", "Medium", "Low", "Unspecified"}, "Invalid priority.")
        out.extend(["", f"### {tid} · {line(t['title'])}", "", ev.claim(t["work"]),
                    "", "Dependencies: " + (", ".join(dependencies) or "None"), "Priority: " + t["priority"],
                    "", "Acceptance criteria", *bullets(acceptance), "", "Verification", *bullets(verification)])
    require(all(dep in ids for group in deps.values() for dep in group), "Unknown task dependency.")
    order = TopologicalSorter(deps)
    order.prepare()
    out.extend(["", "## Execution order", ""])
    while order.is_active():
        ready = sorted(order.get_ready())
        out.append("1. " + ", ".join(ready))
        order.done(*ready)
    out.extend(["", "## Open questions", "", *bullets(items(d["openQuestions"]))])
    return out


def decisions(d, ev):
    fields(d, "title topic sourceSha256 decisions")
    records = array(d["decisions"])
    require(records, "Missing decision records.")
    ids, by_id, starts, successors = set(), {}, {}, {}
    for rec in records:
        fields(rec, "id title state context options decision rationale consequences supersedes evidence")
        rid = identifier(rec["id"], ids)
        by_id[rid] = rec
        state, refs = rec["state"], rec["evidence"]
        require(state in {"Proposed", "Accepted", "Rejected", "Deferred", "Superseded", "Unresolved"},
                "Unknown decision status.")
        ev.links(refs)
        if state in {"Accepted", "Superseded", "Rejected", "Deferred"}:
            relations = {"rejection"} if state == "Rejected" else ACCEPT
            require(user_evidence(refs, relations), "Decision status needs explicit user evidence.")
            first = next(r for r in refs if r["role"] == "user" and r["relation"] in relations)
            starts[rid] = (ev.order[first["file"]], evidence_offset(first, ev.files, ev.root, ev.cache))
        prior = array(rec["supersedes"])
        require(len(set(prior)) == len(prior), "Duplicate replacement.")
        for old in prior:
            successors.setdefault(old, []).append(rid)
    for old, replacements in successors.items():
        require(old in by_id and by_id[old]["state"] == "Superseded", "Invalid superseded decision.")
        for new in replacements:
            require(by_id[new]["state"] in {"Accepted", "Superseded"} and starts[old] < starts[new],
                    "Invalid decision replacement or chronology.")
    out = []
    for rid, rec in by_id.items():
        require(rec["state"] != "Superseded" or rid in successors, "Missing successor.")
        out.extend(["", f"## {rid} · {line(rec['title'])}", "", "Historical status: " + rec["state"],
                    "", line(rec["decision"]), "", ev.links(rec["evidence"]),
                    "", "Supersedes: " + (", ".join(rec["supersedes"]) or "None"),
                    "Superseded by: " + (", ".join(successors.get(rid, [])) or "None")])
        for key in ("context", "options", "rationale", "consequences"):
            out.extend(["", "### " + key.title(), "", *claims(rec[key], ev)])
    return out


TYPES = {"technical-design": ("Technical-Design.md", design),
         "implementation-plan": ("Implementation-Plan.md", plan),
         "decision-record": ("Decision-Record.md", decisions)}


def render(kind, data, manifest, status, generated, root):
    require(data["sourceSha256"] == manifest["sourceSha256"], "Extraction belongs to another snapshot.")
    body = TYPES[kind][1](data, Evidence(root, manifest))
    header = ["# " + line(data["title"]), "", "Document review: " + status, "", "Scope: " + line(data["topic"]),
              "", "Generated: " + generated, "", "Source snapshot: `" + manifest["sourceSha256"] + "`"]
    return ("\n".join(header + body) + "\n").encode("utf8")

def verify_artifact(root, manifest, intro, prd_entry):
    from datetime import datetime
    import hashlib
    import json

    names = [filename for filename, _ in TYPES.values()]
    entries = [name for name in names if f"\nRead [{name}]({name}) first." in intro]
    docs = [name for name in names if (root / name).exists()]
    path = root / "references/artifact.json"
    checksum = path.with_suffix(".sha256")
    if not (entries or docs or path.exists() or checksum.exists()):
        return {}
    require(not prd_entry and len(entries) == 1 and entries == docs, "Invalid artifact entrypoint.")
    raw = path.read_bytes()
    record = json.loads(raw)
    fields(record, "format type status generatedAt extraction")
    kind = record["type"]
    require(type(record["format"]) is int and record["format"] == 1 and kind in TYPES
            and TYPES[kind][0] == docs[0], "Unknown or mismatched artifact format.")
    require(record["status"] in {"Draft", "Approved"}, "Invalid document review status.")
    require(datetime.fromisoformat(record["generatedAt"]).tzinfo is not None, "Invalid timestamp.")
    require(checksum.read_text(encoding="ascii").strip() == hashlib.sha256(raw).hexdigest(),
            "Artifact checksum mismatch.")
    expected = render(kind, record["extraction"], manifest, record["status"], record["generatedAt"], root)
    require((root / docs[0]).read_bytes() == expected, "Markdown differs from structured extraction.")
    return {"artifactType": kind, "artifactVerified": True, "reviewStatus": record["status"]}
