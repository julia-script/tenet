"""Verify typed arguments, reply decoding, continuation state and typed return bytes against Cancun."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
PROJECTS = {
    "precompiles": ("crypto", "Crypto", 0, "e15e8616051a884b1fc06d1bfa1d1e931746fa27cdbff43908d59c8de973da26"),
    "conditional-calls": ("router", "Router", 3, "d722d5668e707f3830953504f8a82ccc7ee1944b62512bfdf3254f14f8e01c35"),
    "conditional-writes": ("router", "Router", 4, "a177dfc3caad22d892ce784ff51cbc5b3ac7dcaaea4cb1bb0aa39742047a3d4a"),
    "reply-helpers": ("recorder", "Recorder", 1, "728796f86cdc4b53845c58c2be8053e9b56807ae0117d374a153e778a2ee7a45"),
    "interfaces": ("oracle", "Consumer", 1, "f293d745870ab348e47b3b7923433f00982070ce9d63f396d078aefa6ddaa6f2"),
    "entry-results": ("book", "Book", 5, "378b55f91df740182edc944e859a8ef64c4138a281ba6379888baa84d8c7fc06"),
    "composed-calls": ("router", "Router", 1, "09100b85caac2ff87b66cebe3be5399018926486393e23143b2d7c8bb0a4e25b"),
    "raw-replies": ("recorder", "Recorder", 1, "11eb55e0871bec3a2caedd8a3f7c3400b7ce0f50a5ea71865e92ae6b1127826f"),
    "entry-bytes": ("relay", "Relay", 1, "c4f2ed55a2918cbc853563621c547aeb3542b231ea031a58a2f51423032d4e4c"),
    "bytes-interface": ("main", "Consumer", 1, "501c9b84ae5a362288836ec3d1b488fded7aeb0713f2a81eeec622d4b777ee8f"),
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tenet", type=Path, required=True)
    ap.add_argument("--anchors", type=Path, required=True)
    ap.add_argument("--project", choices=PROJECTS, action="append")
    args = ap.parse_args()
    for project in args.project or PROJECTS:
        stem, state, fields, expected = PROJECTS[project]
        source = TOOLS.parent / "examples" / project / f"{stem}.tenet"
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"original source changed for {project}")
        with tempfile.TemporaryDirectory() as home:
            native = {"HOME": home, "PATH": "", "TENET_BENDTT": "/nonexistent"}
            subprocess.run([args.tenet.resolve(), "prove", "--check-only", source], env=native, check=True)
            if project == "interfaces":
                text = source.read_text()
                for before, after, diagnostic in [
                    ("flag: Bool <- Tx.ask", "flag: Address <- Tx.ask", "type check rejected"),
                    ("Tx.call(Oracle.route(amount), oracle, U256.zero())", "Tx.ask(Oracle.route(amount), oracle)", "unsupported contract construct"),
                ]:
                    assert text.count(before) == 1
                    changed = Path(home) / "wrong.tenet"
                    changed.write_text(text.replace(before, after))
                    run = subprocess.run([args.tenet.resolve(), "prove", "--check-only", changed],
                                         env=native, capture_output=True, text=True)
                    assert run.returncode and diagnostic in run.stderr, run.stderr
        schema = args.anchors / "generated" / f"{project}.json.gz"
        for folder in [args.anchors, args.anchors / "generated"]:
            corpus = folder / schema.name
            recorded_hash = json.loads((folder / "index.json").read_text())[project]["sha256"]
            if hashlib.sha256(gzip.decompress(corpus.read_bytes())).hexdigest() != recorded_hash:
                raise ValueError(f"frozen corpus changed for {project}")
            subprocess.run([
                sys.executable, TOOLS / "check-uniform-anchors.py", "--tenet", args.tenet,
                "--replay-tools", args.anchors.parent.parent, "--corpus", corpus, "--solidity-layout", schema, "--source", source,
                "--state", state, "--fields", str(fields), "--check-negative",
                *(["--batch-size", "8"] if project == "precompiles" else []),
            ], check=True)


if __name__ == "__main__":
    main()
