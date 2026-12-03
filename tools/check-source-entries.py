"""Check the original contract inventory with clean homes and only the requested verifier."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--bendtt", required=True, type=Path)
    parser.add_argument("--anchors", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    exe = args.tenet.resolve()
    projects = json.loads((args.anchors / "index.json").read_text())
    for name in sorted(projects):
        candidates = [s for s in (root / "examples" / name).glob("*.tenet")
                      if re.search(r"(?m)^contract ", s.read_text())]
        if len(candidates) != 1:
            raise ValueError(f"{name} needs exactly one contract source")
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home, "PATH": "", "TENET_BENDTT": "/nonexistent"}
            subprocess.run([exe, "prove", "--check-only", candidates[0]], env=env, check=True, capture_output=True)
            exported = Path(home) / "entry.bendtt"
            env["TENET_BENDTT"] = str(args.bendtt.resolve())
            result = subprocess.run([exe, "prove", "--verdict", candidates[0], "-o", exported],
                                    env=env, check=True, capture_output=True)
            if result.stderr.count(b"Lean-built BendTT checked book") != 1:
                raise ValueError(f"{name} did not run the independent verifier exactly once")
            names = set(re.findall(rb"(?m)^([^ \n]+) :", exported.read_bytes()))
            if not {b"observed__init", b"observed__entry"}.issubset(names):
                raise ValueError(f"{name} did not export both original entry points")
        print(f"{name} checked", flush=True)


if __name__ == "__main__":
    main()
