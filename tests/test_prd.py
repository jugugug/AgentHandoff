from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-handoff/scripts"))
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
        discussion += [("user", "Other project: billing analytics.")] * 100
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
