"""Portable format-2 navigation. Each topic owns its facts and turn references."""
from pathlib import Path
import hashlib
import json
import re

from artifact_evidence import evidence_offset, line, require

LIMIT = 8192
ENTRY = "references/topics.md"
MARKER = "[Topic and fact index](" + ENTRY + ")"


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf8")


def package(topics, manifest, root):
    files = {Path(t["file"]).name: t for t in manifest["turns"]}
    require(isinstance(topics, list), "Expected topic array.")
    shards, cache, states, names = [], {}, {}, set()
    turn_order = {filename: i for i, filename in enumerate(files)}
    origins = {}
    for topic in topics:
        require(set(topic) == {"title", "files", "facts"}, "Invalid topic fields.")
        title = line(topic["title"])
        require(title not in names, "Duplicate topic title.")
        names.add(title)
        turns = topic["files"]
        require(isinstance(turns, list) and turns and len(turns) == len(set(turns))
                and set(turns) <= files.keys(), "Invalid topic turn references.")
        require(isinstance(topic["facts"], list), "Expected fact array.")
        for fact in topic["facts"]:
            require(set(fact) == {"id", "state", "text", "supersedes", "evidence"}, "Invalid fact fields.")
            fid, state = fact["id"], fact["state"]
            require(re.fullmatch(r"F-[0-9]+", fid) and fid not in states, "Invalid or duplicate fact ID.")
            require(state in {"confirmed", "proposed", "observed", "unconfirmed", "unresolved",
                              "rejected", "superseded"}, "Unknown fact state.")
            line(fact["text"])
            refs = fact["evidence"]
            require(isinstance(refs, list) and refs, "Missing fact evidence.")
            for i, ref in enumerate(refs):
                offset = evidence_offset(ref, files, root, cache)
                if i == 0:
                    origins[fid] = (turn_order[ref["file"]], offset)
                require(ref["file"] in turns, "Fact evidence outside topic.")
            if state == "confirmed":
                require(any(r["role"] == "user" and r["relation"] in {"request", "confirmation", "revision"}
                            for r in refs), "Confirmed decisions need user evidence.")
            prior = fact["supersedes"]
            require(isinstance(prior, list) and len(set(prior)) == len(prior), "Invalid supersedes list.")
            states[fid] = state
        size = len(encode(topic))
        if not shards or shards[-1][0] + size > LIMIT:
            shards.append([0, []])
        shards[-1][0] += size
        shards[-1][1].append(topic)
    for topic in topics:
        for fact in topic["facts"]:
            for old in fact["supersedes"]:
                require(old in states and old != fact["id"] and states[old] == "superseded",
                        "Replacement must reference a superseded fact.")
                # Strict increase also prevents cycles, even across shard boundaries.
                require(origins[old] < origins[fact["id"]],
                        "Replacement must follow its superseded fact in source order.")
    output = {}
    directory = ["# Topic and fact index", "", "Format 2. File names refer to references/conversation/.",""]
    for i, (_, group) in enumerate(shards, 1):
        name = f"navigation-{i:03}.json"
        output["references/" + name] = encode(group)
        directory.append(f"<!-- {name} sha256 {hashlib.sha256(output['references/' + name]).hexdigest()} -->")
        for topic in group:
            directory.append(f"- [{line(topic['title'])}]({name})")
    output[ENTRY] = ("\n".join(directory) + "\n").encode("utf8")
    return output


def verify_navigation(root, manifest):
    parts = sorted((root / "references").glob("navigation-*.json"), key=lambda p: (len(p.name), p.name))
    topics = []
    for part in parts:
        group = json.loads(part.read_bytes())
        require(isinstance(group, list), "Invalid navigation shard.")
        topics.extend(group)
    expected = package(topics, manifest, root)
    require(len(expected) == len(parts) + 1, "Unexpected navigation shard count.")
    for name, data in expected.items():
        require((root / name).read_bytes() == data, "Navigation differs from its directory or canonical records.")
    stats = {"topics": len(topics), "facts": sum(len(topic["facts"]) for topic in topics),
             "shards": len(parts), "indexBytes": (root / "references/index.md").stat().st_size
             + sum(len(data) for data in expected.values())}
    return list(expected), stats
