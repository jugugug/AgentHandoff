from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-handoff/scripts"))
import navigation
from export_prd import export
from generator import ExportError, build, json_bytes, read_json, verify
from snapshot import snapshot, message_record, text_part


class PrdTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        discussion = [("user", "Charge for downloads."), ("assistant", "Add premium search and use SQL."),
                      ("user", "Maybe later."), ("user", "修订：Actually make downloads free."),
                      ("user", "Keep offline copies."), ("user", "Delete all cached copies.")]
        discussion += [("user", f"Billing analytics run {n}: p95 latency {125 + n} ms.") for n in range(100)]
        records = [message_record(i, str(i), role, [text_part(1, text)])
                   for i, (role, text) in enumerate(discussion, 1)]
        self.args = Namespace(snapshot=root / "source.json", metadata=root / "metadata.json",
                              decisions=root / "decisions.json", output_dir=root, approved_draft=None)
        self.args.snapshot.write_bytes(json_bytes(snapshot("fixture", "s", "v1", len(records), {}, records)))
        self.args.metadata.write_bytes(json_bytes(dict(description="Discuss downloads", summary="Downloads discussion",
            questions=[dict(file=f"{i:03}.md", question=text) for i, (_, text) in enumerate(discussion, 1)])))
        self.args.skill_dir = Path(build(self.args)["skillDir"])
        manifest = read_json(self.args.skill_dir / "references/integrity.json")
        self.data = dict(title="Downloads", topic="Download pricing", overview="Customers need downloads.",
                         sourceSha256=manifest["sourceSha256"], outOfScope=[], constraints=[], questions=[], decisions=[])
        for i, (state, text, refs) in enumerate([
            ("superseded", "Charge a fee", [1, 4]), ("confirmed", "Free downloads", [4]),
            ("proposed", "Premium search", [2, 3]), ("unresolved", "Offline retention policy", [5, 6])], 1):
            self.data["decisions"].append(dict(id=f"FR-{i:03}", state=state, text=text,
                evidence=[dict(file=f"{n:03}.md", messageId=str(n), itemPosition=1, partPosition=1,
                               role=discussion[n-1][0], start=0, quote=discussion[n-1][1],
                               relation="revision" if n == 4 else "proposal" if n == 2 else "context")
                          for n in refs], criteria=["Download incurs no charge"] if i == 2 else []))

        final_quote = self.data["decisions"][1]["evidence"][0]
        final_quote.update(start=len("修订：".encode("utf8")), quote="Actually make downloads free.")

    def produce(self):
        self.args.decisions.write_bytes(json_bytes(self.data))
        return Path(export(self.args)["prd"])

    def enriched_metadata(self):
        old, new, proposal = self.data["decisions"][:3]
        facts = [dict(id=f"F-{i}", state=d["state"], text=d["text"], evidence=d["evidence"],
                      supersedes=["F-1"] if i == 2 else [])
                 for i, d in enumerate([old, new, proposal], 1)]
        meta = read_json(self.args.metadata)
        meta.update(indexFormat=2, topics=[
            dict(title="Download pricing", files=["001.md", "004.md"], facts=facts[:2]),
            dict(title="Search architecture", files=["002.md", "003.md"], facts=facts[2:]),
            dict(title="Product revisions", files=["003.md", "004.md"], facts=[])])
        return meta

    def test_enriched_navigation_and_prd(self):
        meta = self.enriched_metadata()
        legacy = self.args.skill_dir
        turns = [f"{n + 7:03}.md" for n in range(100)]
        endpoints = [
            dict(file=turns[n], messageId=str(n + 7), itemPosition=1, partPosition=1, role="user",
                 start=0, quote=f"Billing analytics run {n}: p95 latency {125 + n} ms.", relation="context")
            for n in (0, 99)]
        meta["topics"].append(dict(title="Billing latency series", files=turns, facts=[
            dict(id="F-4", state="observed", text="Across runs 0–99, p95 rose from 125 to 224 ms.",
                 supersedes=[], evidence=endpoints)]))
        self.args.metadata.write_bytes(json_bytes(meta))
        root = Path(build(self.args)["skillDir"])
        self.args.skill_dir = root
        result = verify(root, self.args.snapshot)
        index_bytes = sum((root / name).stat().st_size for name in
                          ["references/index.md", *result["navigationFiles"]])
        self.assertEqual(result["indexStats"], dict(topics=4, facts=4, shards=1, indexBytes=index_bytes))
        for name in result["conversationFiles"]:
            self.assertEqual((legacy / name).read_bytes(), (root / name).read_bytes())
        pricing = read_json(root / result["navigationFiles"][0])[0]
        self.assertEqual(pricing["files"], ["001.md", "004.md"])
        self.assertEqual(pricing["facts"][1]["supersedes"], ["F-1"])
        draft = self.produce().parent
        self.args.approved_draft = draft
        approved = self.produce().parent
        self.assertEqual(verify(approved)["reviewStatus"], "Approved")
        (root / result["navigationFiles"][0]).unlink()
        with self.assertRaises((ValueError, OSError)):
            verify(root)

    def test_navigation_constraints(self):
        manifest = read_json(self.args.skill_dir / "references/integrity.json")
        cases = [
            ("duplicate ID", "old", {"id": "F-3"}, "duplicate fact ID"),
            ("unknown target", "new", {"supersedes": ["F-99"]}, "reference a superseded"),
            ("target still active", "old", {"state": "observed"}, "reference a superseded"),
            ("unknown turn", "topic", {"files": ["001.md", "0999.md"]}, "topic turn references"),
            ("evidence outside topic", "topic", {"files": ["001.md"]}, "outside topic"),
        ]
        for label, target, change, error in cases:
            topics = self.enriched_metadata()["topics"]
            topic = topics[0]
            old, new = topic["facts"]
            {"old": old, "new": new, "topic": topic}[target].update(change)
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, error):
                navigation.package(topics, manifest, self.args.skill_dir)

        for cycle in (False, True):
            topics = self.enriched_metadata()["topics"]
            old, new = topics[0]["facts"]
            old["supersedes"] = [new["id"]]
            new.update(state="superseded", supersedes=[old["id"]] if cycle else [])
            with self.subTest(cycle=cycle), self.assertRaisesRegex(ValueError, "source order"):
                navigation.package(topics, manifest, self.args.skill_dir)

    def test_navigation_shard_and_directory_integrity(self):
        meta = self.enriched_metadata()
        self.args.metadata.write_bytes(json_bytes(meta))
        with patch.object(navigation, "LIMIT", 512):
            root = Path(build(self.args)["skillDir"])
            result = verify(root)
            self.assertGreater(result["indexStats"]["shards"], 1)
            shard = root / result["navigationFiles"][0]
            group = read_json(shard)
            group[0]["facts"][0]["text"] = "Edited decision"
            for path, changed in [(shard, json_bytes(group)), (root / navigation.ENTRY, b"# Wrong directory\n")]:
                original = path.read_bytes()
                path.write_bytes(changed)
                with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, "directory"):
                    verify(root)
                path.write_bytes(original)

    def test_empty_navigation(self):
        meta = self.enriched_metadata()
        for topics in ([], [meta["topics"][2]]):
            meta["topics"] = topics
            self.args.metadata.write_bytes(json_bytes(meta))
            stats = verify(build(self.args)["skillDir"])["indexStats"]
            self.assertEqual((stats["topics"], stats["facts"], stats["shards"]),
                             (len(topics), 0, len(topics)))

    def test_bad_fact_anchors(self):
        for field, value in [("file", "999.md"), ("messageId", "missing"), ("role", "assistant"),
                             ("start", 1), ("quote", "30 seconds")]:
            meta = self.enriched_metadata()
            meta["topics"][0]["facts"][1]["evidence"][0][field] = value
            self.args.metadata.write_bytes(json_bytes(meta))
            with self.subTest(field=field), self.assertRaises(ValueError):
                build(self.args)

    def test_resolution_review_and_isolation(self):
        prd = self.produce()
        self.assertFalse((self.args.skill_dir / "PRD.md").exists())
        content = prd.read_text(encoding="utf8")
        formal, questions = content.split("## Open Questions")
        self.assertIn("Free downloads", formal)
        for excluded in ("Charge a fee", "Premium search", "SQL", "analytics", "retention policy"):
            self.assertNotIn(excluded, formal)
        self.assertIn("Premium search", questions)
        self.assertIn("retention policy", questions)
        self.assertIn("Status: Draft", content)
        self.assertTrue(verify(prd.parent, self.args.snapshot)["complete"])
        self.args.approved_draft = prd.parent
        self.assertIn("Status: Approved", self.produce().read_text(encoding="utf8"))
        prd.write_text(content + "altered", encoding="utf8")
        with self.assertRaises((ExportError, ValueError)):
            self.produce()

    def test_invalid_extraction(self):
        decision = self.data["decisions"][1]
        for field, value in (("evidence", []),
                             ("criteria", []), ("id", "FR-001"), ("state", "Approved")):
            with self.subTest(field=field, value=value):
                old = decision[field]
                decision[field] = value
                with self.assertRaises((ExportError, ValueError)):
                    self.produce()
                decision[field] = old
        ref = decision["evidence"][0]
        for key, value in (("file", "../004.md"), ("file", "999.md"), ("role", "assistant"),
                           ("messageId", "missing"), ("itemPosition", 2), ("partPosition", 2),
                           ("start", -1), ("start", 1), ("quote", "Offer Word downloads."),
                           ("relation", "proposal")):
            with self.subTest(key=key):
                old = ref[key]
                ref[key] = value
                with self.assertRaises(ValueError):
                    self.produce()
                ref[key] = old
        # Even a real suggestion with a falsely claimed confirmation relation cannot qualify.
        decision["evidence"] = [dict(self.data["decisions"][2]["evidence"][0], relation="confirmation")]
        with self.assertRaises(ValueError):
            self.produce()
        self.data["sourceSha256"] = "other"
        with self.assertRaises((ExportError, ValueError)):
            self.produce()

    def test_delivered_package_verification(self):
        folder = self.produce().parent
        cli = Path(__file__).resolve().parents[1] / "agent-handoff/scripts/export_prd.py"
        command = [sys.executable, cli, "verify", "--skill-dir", folder]
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.args.approved_draft = folder
        approved = self.produce().parent
        self.assertEqual(verify(approved)["reviewStatus"], "Approved")
        self.data["decisions"][1]["criteria"].append("Only approved after review")
        with self.assertRaises(ExportError):
            self.produce()
        for name in ("PRD.md", "references/prd.json", "references/conversation/004.md"):
            path = folder / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises((ExportError, ValueError)):
                verify(folder)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            path.write_bytes(original)
        path = folder / "references/prd.json"
        legacy = read_json(path)
        legacy["format"] = 1
        path.write_bytes(json_bytes(legacy))
        with self.assertRaisesRegex(ValueError, "format 2"):
            verify(folder)
        self.assertNotIn("prdVerified", verify(self.args.skill_dir))

    def test_empty_topic_and_empty_source(self):
        self.data.update(decisions=[], overview="No decisions on this topic.", questions=["What should be delivered?"])
        self.assertIn("What should be delivered?", self.produce().read_text(encoding="utf8"))
        with self.assertRaises((ExportError, ValueError)):
            snapshot("fixture", "s", "v1", 0, {}, [])
