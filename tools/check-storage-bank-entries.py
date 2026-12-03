"""Replay original frozen source entries with separate persistent and transient storage."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
SCHEMAS = [
    ("transient", "scratch.tenet", "Scratch", ["transient:0:256", "slot:0:256"]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    terms = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
    data, word = terms["data"], terms["word"]
    roots = 0
    for project, filename, state, schema in SCHEMAS:
        source = TOOLS.parent / "examples" / project / filename
        for folder in [args.anchors, args.anchors / "generated"]:
            index = json.loads((folder / "index.json").read_text())[project]
            corpus = folder / (project + ".json.gz")
            if hashlib.sha256(gzip.decompress(corpus.read_bytes())).hexdigest() != index["sha256"]:
                raise ValueError(f"incorrect frozen {project} corpus in {folder}")
            roots += index["root_cases"]
            layout = [arg for i, item in enumerate(schema) for arg in ("--scalar", f"{i}:{item}")]
            subprocess.run([sys.executable, TOOLS / "check-uniform-anchors.py", "--tenet", tenet,
                            "--corpus", corpus, "--source", source, "--state", state,
                            "--fields", str(len(schema)), "--check-negative", *layout], check=True)

    # The initial transaction clears the entire transient bank, while an
    # ordinary call observes whatever transient values its caller supplied.
    with tempfile.TemporaryDirectory() as temp:
        book = Path(temp) / "scratch.bendtt"
        source = TOOLS.parent / "examples/transient/scratch.tenet"
        subprocess.run([tenet, "prove", "--verdict", source, "-o", book], check=True)
        field = lambda n: data("access_3a_TransientSlot", word(n, 256))
        before = data("Scratch", field(31), word(47, 256))
        after = data("Scratch", field(0), word(47, 256))
        with book.open("a") as out:
            out.write(f"BankReset : {{(clear__transient {before}) == {after} : Scratch}} = {{==}}\n")
        subprocess.run([tenet, "kernel", book], check=True)
        with book.open("a") as out:
            out.write(f"BankLeak : {{(clear__transient {before}) == {before} : Scratch}} = {{==}}\n")
        bad = subprocess.run([tenet, "kernel", book], text=True, capture_output=True)
        if bad.returncode != 1 or "native type check rejected BankLeak" not in bad.stderr:
            raise ValueError("stale transient value unexpectedly survived a transaction boundary")
    print(f"Verified {len(SCHEMAS)} of the 48 frozen projects in this storage slice across {roots} original and generated roots.")


if __name__ == "__main__":
    main()
