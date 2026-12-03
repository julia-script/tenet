#!/usr/bin/env python3
"""Check the complete reviewed OpenZeppelin ERC-20 entry against pinned raw Cancun frames."""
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
        "--corpus", root / "openzeppelin.json.gz", "--state", "Token", "--fields", "4",
        "--mapping", "2:1:0", "--mapping", "3:2:1", "--check-negative",
        "--constant-slot", f"3:{short_string('My Token')}",
        "--constant-slot", f"4:{short_string('MTKN')}",
    ], check=True)
    sys.path.insert(0,str(root.parent))
    terms = runpy.run_path(str(root.parent / "check-uniform-anchors.py"))
    corpus = json.loads(gzip.decompress((root / "openzeppelin.json.gz").read_bytes()))
    cases, _ = terms["subject_frames"](corpus)
    mapping = {2: 1, 3: 2}
    paths = terms["mapping_paths"](corpus, mapping, {2: 0, 3: 1})
    constants = {3: short_string("My Token"), 4: short_string("MTKN")}
    # These mutations preserve types and public selectors. Each has a concrete
    # original-Cancun execution that refutes its receipt equation.
    original = config.source.read_text()
    for before, after, label in [
        ("@abi(solidity)\n", "", "trailing data transfer"),
        ("!= U256.max()", "== U256.max()", "finite transfer"),
        ("ERC20InsufficientBalance{src,have,n}", "ERC20InsufficientBalance{src,n,have}", "insufficient balance"),
    ]:
        assert before in original
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            mutant, staged, book = work / "mutant.tenet", work / "probe.tenet", work / "probe.bendtt"
            mutant.write_text(original.replace(before,after,1))
            terms["export_observer"](config.tenet.resolve(),mutant,staged,book)
            index = corpus["labels"].index(label)
            pool = terms["BytePool"]()
            claim = terms["proposition"](corpus, index, cases[index], "Token", 4,
                                         mapping, paths, pool, False, constants)
            with book.open("a") as f:
                pool.flush(f)
                f.write(claim)
            rejected = subprocess.run([config.tenet.resolve(),"kernel",book],text=True,capture_output=True)
            assert rejected.returncode and f"rejected Anchor{index}" in rejected.stderr, rejected
    with tempfile.TemporaryDirectory() as directory:
        subject = Path(directory) / "guards.tenet"
        subject.write_text(original.replace("Tx.caller() == self.admin", "self.admin == Tx.caller()")
                           .replace("dst != Address.zero()", "Address.zero() != dst"))
        subprocess.run([config.tenet.resolve(), "prove", "--verdict", subject], check=True)
        subject.write_text(original.replace("ERC20InsufficientBalance{src,have,n}",
                                            "ERC20InsufficientBalance{have,src,n}", 1))
        result = subprocess.run([config.tenet.resolve(), "prove", "--check-only", subject],
                                text=True, capture_output=True)
        typed_move = ("native type check rejected private.move", "native type check rejected continuation.move.")
        if result.returncode != 1 or not any(message in result.stderr for message in typed_move):
            raise ValueError("exchanging the address and balance in the custom error must fail its source type")
    print("The strict ABI, finite allowance and custom error mutations failed their respective Cancun receipts.")


if __name__ == "__main__":
    main()
