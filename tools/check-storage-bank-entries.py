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
    ("word-keys", "keys.tenet", "KeyBooks", ["256", "256", "160:256", "256:160"]),
    ("signed-map-keys", "sides.tenet", "Sides", ["256:1", "1:256"]),
    ("bytes32", "digest.tenet", "Digest", ["slot:0:256"]),
    ("signed", "order.tenet", "Order", ["slot:0:256"]),
    ("nominal-transient", "main.tenet", "Scratch",
     ["slot:0:256:Bytes32", "slot:1:256:I256", "transient:0:256:Bytes32", "transient:1:256:I256"]),
    ("transient", "scratch.tenet", "Scratch", ["transient:0:256", "slot:0:256"]),
]

SOURCE_HASHES = {
    "signed-map-keys": "290deaba1a968e05b9d9730b002aacee1c80ce9596ede8995b5e458658234ba3",
    "word-keys": "f06bf3b77fdc0e1fc65ea070b894747c5c4f934903ee67c348ad970fa2aac7f1",
    "transient": "fb393cd3a356bc465851858255ceba9dea6d558faf11beca59e0a4b784bf5b8b",
    "nominal-transient": "7e4843fbdf1e395bd2771b6e74e85ee45f476da09e124c21c66e56841d458977",
    "bytes32": "6a28ac0bb0deaeffc4758d3d1dbbc0d89f116a52fb6715c1b56a5cb2fdf9d1f8",
    "signed": "6581af9d35189ec80fcde660cf714ded5ecccd3a93b3c45a2512d14e20887b79",
}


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
        if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_HASHES[project]:
            raise ValueError(f"{project} differs from its original frozen source")
        for folder in [args.anchors, args.anchors / "generated"]:
            index = json.loads((folder / "index.json").read_text())[project]
            corpus = folder / (project + ".json.gz")
            if hashlib.sha256(gzip.decompress(corpus.read_bytes())).hexdigest() != index["sha256"]:
                raise ValueError(f"incorrect frozen {project} corpus in {folder}")
            roots += index["root_cases"]
            layout = []
            for i, item in enumerate(schema):
                parts = item.split(":")
                if parts[0].isdigit():
                    layout.extend(["--mapping", f"{i}:{len(parts)}", "--keys", f"{i}:{item}"])
                else:
                    layout.extend(["--scalar", f"{i}:{item}"])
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
        original = (TOOLS.parent / "examples/nominal-transient/main.tenet").read_text()
        wrong = Path(temp) / "swapped.tenet"
        wrong.write_text(original.replace("self.digest := hash", "self.digest := amount", 1)
                         .replace("self.delta := amount", "self.delta := hash", 1))
        rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
        if rejected.returncode != 1 or "native type check rejected action.capture" not in rejected.stderr:
            raise ValueError("exchange of nominal signed and fixed-bytes operands must fail type checking")
        for name, old, new, action in [
            ("word-keys/keys.tenet", "self.digests[digest]", "self.digests[index]", "mark"),
            ("signed-map-keys/sides.tenet", "self.numbers[index][side]", "self.numbers[side][index]", "put"),
        ]:
            text = (TOOLS.parent / "examples" / name).read_text()
            wrong.write_text(text.replace(old, new, 1))
            rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
            if rejected.returncode != 1 or f"native type check rejected action.{action}" not in rejected.stderr:
                raise ValueError(f"wrong key representation in {action} was accepted")
    print(f"Verified {len(SCHEMAS)} of the 48 frozen projects in this storage slice across {roots} original and generated roots.")


if __name__ == "__main__":
    main()
