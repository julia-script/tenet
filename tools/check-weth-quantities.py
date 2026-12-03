#!/usr/bin/env python3
"""Verify the reviewed WETH source edit and exercise the frozen withdrawal."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OLD = "4036b5dd474fb29366bb47e919040d7a5f1feb7828f2e47b9ceb54dacfd67ea9"
NEW = "de4f6da300ebf283e84078a1fb0e0fce7918d613caef50a8d7f85cca3e654483"


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    binary = args.parse_args().tenet.resolve()
    source = (ROOT / "spike/s2/contracts/weth/weth.tenet").read_text()
    # WETH spells arithmetic through word primitives. Every '+' in this file
    # is one of the 12 reviewed quantity markers.
    assert source.count("+") == 12
    assert hashlib.sha256(source.encode()).hexdigest() == NEW
    assert hashlib.sha256(source.replace("+", "").encode()).hexdigest() == OLD
    prefix = source[:source.index("  view name()")]
    start, end = source.index("  entry withdraw("), source.index("  entry approve(")
    withdraw = prefix + source[start:end]
    with tempfile.TemporaryDirectory() as work:
        path, book = Path(work) / "withdraw.tenet", Path(work) / "proof.bendtt"
        path.write_text(withdraw)
        subprocess.run([binary, "prove", "--verdict", path, "-o", book], check=True)
        assert "action.withdraw :" in book.read_text()
        for token in ("+wad", "+who", "+old", "+"):
            assert token in withdraw
            path.write_text(withdraw.replace(token, token.lstrip("+")))
            out = subprocess.run([binary, "prove", "--check-only", path], text=True, capture_output=True)
            assert out.returncode and "native live check rejected action.withdraw" in out.stderr, out
    print("The reviewed quantities reconstruct the frozen input. Both kernels accepted the withdrawal and all four missing-quantity controls failed.")


if __name__ == "__main__":
    main()
