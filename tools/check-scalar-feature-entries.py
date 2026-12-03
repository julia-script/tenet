#!/usr/bin/env python3
"""Check the original arithmetic, typed log/error and guarded view features at their public entry."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
EXAMPLES = TOOLS.parent / "examples"
PROJECTS = (
    ("checked-add", "counter", "Counter"),
    ("multiplication", "product", "Scale"),
    ("typed-events", "observations", "Observations"),
    ("constructor-events", "launch", "Launch"),
    ("result-view", "limits", "Limits"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as home:
        native = {"HOME": home, "PATH": "", "TENET_BENDTT": "/nonexistent"}
        for project, filename, state in PROJECTS:
            src = EXAMPLES / project / (filename + ".tenet")
            subprocess.run([tool, "prove", "--check-only", src], env=native, check=True)
            for folder in (args.anchors, args.anchors / "generated"):
                subprocess.run([sys.executable, TOOLS / "check-uniform-anchors.py", "--tenet", tool,
                                "--source", src, "--corpus", folder / (project + ".json.gz"),
                                "--state", state, "--fields", "1", "--check-negative"], check=True)
        checks = (
            ("checked-add/counter", "U256.check_fits(old, delta)", "U256.check_fits(delta, old)", "type check rejected"),
            ("multiplication/product", "U256.check_mul_fits(a,b)", "U256.check_mul_fits(b,a)", "type check rejected"),
            ("result-view/limits", "return U256.sub", "self.budget := n\n      return U256.sub", "unsupported contract construct"),
            ("typed-events/observations", "Indexed{enabled, delta, tag}", "Indexed{enabled, tag, delta}", "type check rejected"),
        )
        for i, (filename, before, after, diagnostic) in enumerate(checks):
            original = (EXAMPLES / (filename + ".tenet")).read_text()
            assert original.count(before) == 1
            path = Path(home) / f"wrong{i}.tenet"
            path.write_text(original.replace(before, after))
            refused = subprocess.run([tool, "prove", "--check-only", path], env=native, capture_output=True, text=True)
            assert refused.returncode and diagnostic in refused.stderr, refused.stderr


if __name__ == "__main__":
    main()
