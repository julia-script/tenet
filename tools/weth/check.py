#!/usr/bin/env python3
"""Check the complete reviewed WETH9 entry against pinned raw Cancun frames."""
import argparse
import gzip
import json
import runpy
import tempfile
from pathlib import Path
import subprocess
import sys


def short_string(value):
    raw = value.encode()
    return int.from_bytes(raw.ljust(31,b"\0")+bytes([2*len(raw)]), "big")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", required=True, type=Path)
    args.add_argument("--source", required=True, type=Path)
    config = args.parse_args()
    root = Path(__file__).resolve().parent
    subprocess.run([
        sys.executable, root.parent / "check-uniform-anchors.py",
        "--tenet", config.tenet, "--source", config.source,
        "--corpus", root / "ds-weth9.json.gz", "--state", "WrappedEther", "--fields", "2",
        "--mapping", "0:1:3", "--mapping", "1:2:4", "--stipend", "--check-negative",
        "--constant-slot", f"0:{short_string('Wrapped Ether')}",
        "--constant-slot", f"1:{short_string('WETH')}", "--constant-slot", "2:18",
    ], check=True)
    sys.path.insert(0,str(root.parent))
    terms = runpy.run_path(str(root.parent / "check-uniform-anchors.py"))
    corpus = json.loads(gzip.decompress((root / "ds-weth9.json.gz").read_bytes()))
    cases, _ = terms["subject_frames"](corpus)
    mapping = {0: 1, 1: 2}
    paths = terms["mapping_paths"](corpus, mapping, {0: 3, 1: 4})
    constants = {0: short_string("Wrapped Ether"), 1: short_string("WETH"), 2: 18}
    # These mutations preserve types and public selectors. Each has a concrete
    # original-Cancun execution that refutes its receipt equation.
    original = config.source.read_text()
    for before, after, label in [
        ("!= U256.max()", "== U256.max()", "delegated finite transfer"),
        ("U256.sub_wrap(old,wad)", "U256.add_wrap(old,wad)", "positive withdraw"),
    ]:
        assert before in original
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            mutant, staged, book = work / "mutant.tenet", work / "probe.tenet", work / "probe.bendtt"
            mutant.write_text(original.replace(before,after,1))
            terms["export_observer"](config.tenet.resolve(),mutant,staged,book)
            index = corpus["labels"].index(label)
            pool = terms["BytePool"]()
            claim = terms["proposition"](corpus, index, cases[index], "WrappedEther", 2,
                                         mapping, paths, pool, True, constants)
            with book.open("a") as f:
                pool.flush(f)
                f.write(claim)
            rejected = subprocess.run([config.tenet.resolve(),"kernel",book],text=True,capture_output=True)
            assert rejected.returncode and f"rejected Anchor{index}" in rejected.stderr, rejected
    print("The finite-allowance and withdrawal-debit source mutations failed their original Cancun receipts.")


if __name__ == "__main__":
    main()
