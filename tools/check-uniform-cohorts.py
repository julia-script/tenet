#!/usr/bin/env python3
"""Replay both pre-migration Cancun corpora against the current source frontend."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# The same field order and mapping depth are used for initial and returned states.
SUBJECTS = (
    ("word-views", "math.tenet", "Math", 0, ()),
    ("register", "register.tenet", "Register", 2, ()),
    ("guarded-init", "cap.tenet", "Cap", 3, ()),
    ("bool", "flags.tenet", "Flags", 1, ()),
    ("vault", "vault.tenet", "Vault", 2, ("1:1",)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    parser.add_argument("--bendtt", type=Path, required=True)
    args = parser.parse_args()
    for project, filename, state, fields, mappings in SUBJECTS:
        for corpus in (args.anchors, args.anchors / "generated"):
            command = [sys.executable, ROOT / "tools/check-uniform-anchors.py",
                       "--tenet", args.tenet, "--bendtt", args.bendtt,
                       "--source", ROOT / "examples" / project / filename,
                       "--state", state, "--fields", str(fields),
                       "--corpus", corpus / (project + ".json.gz"), "--check-negative"]
            for mapping in mappings:
                command += ["--mapping", mapping]
            subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
