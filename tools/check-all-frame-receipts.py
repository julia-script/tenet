"""Check all 96 original and generated source cohorts and reconcile their receipts."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tenet, anchors = args.tenet.resolve(), args.anchors.resolve()
    with tempfile.TemporaryDirectory(prefix="tenet-frame-reports-") as reports:
        env = dict(os.environ, TENET_FRAME_REPORTS=reports)
        env.pop("TENET_BEND", None)

        def run(script, *options):
            subprocess.run([sys.executable, TOOLS / script, "--tenet", tenet, *options], env=env, check=True)

        for script in ("check-scalar-feature-entries.py", "check-contract-helpers.py", "check-call-entries.py",
                       "check-frame-inventory.py", "check-storage-bank-entries.py"):
            run(script, "--anchors", anchors)
        for folder in (anchors, anchors / "generated"):
            run("check-uniform-anchors.py", "--source", TOOLS.parent / "examples/bytes/packet.tenet",
                "--corpus", folder / "bytes.json.gz", "--state", "Packet", "--fields", "1", "--check-negative")
        run("check-frame-inventory.py", "--anchors", anchors, "--verify-reports", reports)


if __name__ == "__main__":
    main()
