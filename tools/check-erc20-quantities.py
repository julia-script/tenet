#!/usr/bin/env python3
"""Verify the complete ERC-20 and each independently necessary source annotation."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OLD = "d8b2588a02b68de30e9b2de0ab3570d76d49f72989439970b7544f64709f432a"
NEW = "2c59131716b4916ff3ed8cc724806ee30c80f79dca1006c9ff50d2787a6247d6"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    path = ROOT / "spike/s2/contracts/erc20/token.tenet"
    source = path.read_text()
    markers = list(re.finditer(r"\+(?=\w)", source))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == NEW and len(markers) == 18
    before = re.sub(r"\+(?=\w)", "", source.replace("@abi(solidity)\n", "", 1))
    assert hashlib.sha256(before.encode()).hexdigest() == OLD
    with tempfile.TemporaryDirectory() as tmp:
        variant, book = Path(tmp) / "variant.tenet", Path(tmp) / "token.bendtt"
        subprocess.run([tool, "prove", "--verdict", path, "-o", book], check=True)
        for marker in markers:
            offset = marker.start()
            (kind, name) = re.findall(r"^  (action|entry) (\w+)\(", source[:offset], re.M)[-1]
            expected = ("private." if kind == "action" else "action.") + name
            variant.write_text(source[:offset] + source[offset + 1:])
            run = subprocess.run([tool, "prove", "--check-only", variant], text=True, capture_output=True)
            assert run.returncode == 1 and "native live check rejected " + expected in run.stderr, run
    print("Both kernels checked the complete ERC-20. All 18 individual annotation removals were rejected.")


if __name__ == "__main__":
    main()
