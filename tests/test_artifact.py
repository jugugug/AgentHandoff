"""Mixed-language retrieval history, with independent design, task and decision extractions."""
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "agent-handoff/scripts"
sys.path.insert(0, str(SCRIPTS))
from artifact_formats import DESIGN, render
from export_artifact import export
from generator import build, json_bytes, read_json, verify
from snapshot import snapshot, message_record, text_part


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        rows = [("user", "Use a timeline."), ("assistant", "Add a vector index?"),
                ("user", "不要向量模型。"), ("user", "Use topic and fact indexes instead."),
                ("assistant", "Try sharding by topic."), ("user", "Revise the default to one shard.")]
        records = [message_record(i, str(i), role, [text_part(1, text)])
                   for i, (role, text) in enumerate(rows, 1)]
        self.refs = [dict(file=f"{i:03}.md", messageId=str(i), itemPosition=1, partPosition=1,
                          start=0, role=role, quote=text, relation=rel)
                     for i, ((role, text), rel) in enumerate(zip(rows, [
                         "request", "proposal", "rejection", "revision", "proposal", "revision"]), 1)]
        self.args = Namespace(snapshot=root/"source.json", metadata=root/"meta.json",
                              decisions=root/"input.json", approved_draft=None, output_dir=root)
        self.args.snapshot.write_bytes(json_bytes(snapshot("fixture", "s", "v1", len(rows), {}, records)))
        self.args.metadata.write_bytes(json_bytes(dict(description="Retrieval", summary="Index design",
            questions=[dict(file=r["file"], question=r["quote"]) for r in self.refs], indexFormat=2,
            topics=[dict(title="Navigation", files=[r["file"] for r in self.refs], facts=[])])))
        self.root = self.args.skill_dir = Path(build(self.args)["skillDir"])
        self.manifest = read_json(self.root/"references/integrity.json")
        self.base = dict(title="检索升级", topic="AgentHandoff retrieval", sourceSha256=self.manifest["sourceSha256"])

    def claim(self, text, origin="Derived", *indices):
        return dict(text=text, origin=origin, evidence=[self.refs[i] for i in indices])

    def design(self):
        return dict(self.base, sections={"Architecture": [
            self.claim("Topic and fact indexes", "User-confirmed", 3),
            self.claim("The assistant suggested topic-based sharding", "Source-grounded", 4),
            self.claim("Separate renderers", "Proposed")],
            "Open Questions": [self.claim("Shard naming remains open.")]})

    def plan(self):
        def task(i, deps):
            return dict(id=f"T-{i}", title=f"Verify retrieval case {i}",
                        work=self.claim("Check the topic link against the frozen file", "Derived", 3),
                        dependencies=deps, priority="Unspecified", acceptance=["The link resolves."],
                        verification=["Open the referenced turn and compare its message ID."])
        return dict(self.base, objectives=[self.claim("Add topic navigation", "User-confirmed", 3)],
                    tasks=[task(2, ["T-1"]), task(1, []), task(3, [])], openQuestions=[])

    def adr(self):
        def record(i, state, anchors, prior=()):
            return dict(id=f"D-{i}", title=f"Option {i}", decision=self.refs[anchors[0]]["quote"] if anchors else "Undecided",
                        state=state, supersedes=list(prior), evidence=[self.refs[n] for n in anchors],
                        context=[], options=[], rationale=[], consequences=[])
        return dict(self.base, decisions=[record(1, "Superseded", [0]), record(2, "Rejected", [1, 2]),
                    record(3, "Superseded", [3], ["D-1"]), record(4, "Proposed", [4]),
                    record(5, "Accepted", [5], ["D-3"]), record(6, "Unresolved", [])])

    def check(self, kind, data):
        return render(kind, data, self.manifest, "Draft", "2026-01-01T00:00:00Z", self.root).decode()

    def test_design_complete_sparse_and_unconfirmed(self):
        d = self.design()
        self.assertIn("Unspecified.", self.check("technical-design", d))
        for name in DESIGN:
            d["sections"].setdefault(name, [self.claim("Possible next step", "Proposed")])
        self.assertIn("## Data Flow", self.check("technical-design", d))
        d["sections"]["Architecture"][1]["origin"] = "User-confirmed"
        with self.assertRaisesRegex(ValueError, "user evidence"):
            self.check("technical-design", d)

    def test_plan_order_missing_details_and_dependencies(self):
        p = self.plan()
        self.assertIn("1. T-1, T-3\n1. T-2", self.check("implementation-plan", p))
        for deps in (["T-1"], ["T-2"], ["T-404"]):
            p["tasks"][1]["dependencies"] = deps
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                self.check("implementation-plan", p)
        p.update(tasks=[], openQuestions=["What behavior should be delivered?"])
        self.assertIn("What behavior", self.check("implementation-plan", p))
        p = self.plan()
        p["tasks"][0]["acceptance"] = []
        with self.assertRaises(ValueError):
            self.check("implementation-plan", p)

    def test_decision_lifecycle_and_chronology(self):
        d = self.adr()
        self.assertIn("Superseded by: D-5", self.check("decision-record", d))
        for state in ("Accepted", "Rejected", "Deferred"):
            d["decisions"][3]["state"] = state
            with self.subTest(state=state), self.assertRaisesRegex(ValueError, "user evidence"):
                self.check("decision-record", d)
        d = self.adr()
        d["decisions"][4]["evidence"] = [self.refs[0]]
        with self.assertRaisesRegex(ValueError, "chronology"):
            self.check("decision-record", d)

    def test_schemas_ids_empty_content_and_evidence(self):
        for kind, data in [("decision-record", dict(self.base, decisions=[])),
                           ("technical-design", dict(self.base, sections={})),
                           ("implementation-plan", dict(self.plan(), unexpected=[]))]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.check(kind, data)
        d = self.adr()
        d["decisions"][1]["id"] = "D-1"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check("decision-record", d)
        for key, value in [("messageId", "foreign"), ("start", 1), ("quote", "Not in the source")]:
            d = self.design()
            d["sections"]["Architecture"][0]["evidence"] = [dict(self.refs[3], **{key: value})]
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check("technical-design", d)

    def test_verified_drafts_approval_tamper_and_cli(self):
        for kind, data in [("technical-design", self.design()), ("implementation-plan", self.plan()),
                           ("decision-record", self.adr())]:
            with self.subTest(kind=kind):
                self.args.approved_draft = None
                self.args.decisions.write_bytes(json_bytes(data))
                doc = Path(export(self.args, kind)[kind])
                self.args.approved_draft = doc.parent
                approved = Path(export(self.args, kind)[kind])
                result = verify(approved.parent, self.args.snapshot)
                self.assertEqual((result["reviewStatus"], result["indexFormat"]), ("Approved", 2))
                self.assertEqual(read_json(approved.parent/"references/artifact.json")["extraction"], data)
                subprocess.run([sys.executable, SCRIPTS/"export_artifact.py", "verify", "--type", kind,
                                "--skill-dir", doc.parent], check=True, capture_output=True)
                self.args.decisions.write_bytes(json_bytes(dict(data, title="Changed")))
                with self.assertRaisesRegex(Exception, "unchanged"):
                    export(self.args, kind)
                doc.write_bytes(doc.read_bytes()+b"edit")
                with self.assertRaisesRegex(ValueError, "Markdown"):
                    verify(doc.parent)
