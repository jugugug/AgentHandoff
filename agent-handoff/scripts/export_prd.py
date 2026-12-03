"""Backward-compatible PRD command."""
import argparse
import json
import sys

from generator import ExportError, require, verify
from export_artifact import export as export_artifact


def export(args):
    return export_artifact(args, "prd")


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
