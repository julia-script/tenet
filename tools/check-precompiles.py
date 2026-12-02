#!/usr/bin/env python3
"""Call all Cancun precompiles through the native EVM at the exact published gas."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
GETH = ("https://raw.githubusercontent.com/ethereum/go-ethereum/"
        "eb00f1694c9265f6909c19995a535eef246dcf1e/core/vm/testdata/precompiles/")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, help="directory of go-ethereum precompile fixtures")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        exe = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
        code, calldata = work / "code", work / "calldata"
        subprocess.run(["silk","build"], cwd=ROOT, check=True)
        count = 0

        def check(target, data, gas, expected):
            nonlocal count
            # Copy calldata, STATICCALL, and return success followed by exact returndata.
            code.write_bytes(bytes.fromhex("365f5f375f5f365f60") + bytes([target, 0x63]) +
                             gas.to_bytes(4, "big") + bytes.fromhex("fa5f523d5f60203e3d6020015ff3"))
            calldata.write_bytes(data)
            actual = subprocess.check_output([exe,"frame",code,calldata,"--output"])
            result = int(expected is not None).to_bytes(32, "big") + (expected or b"")
            assert actual == result, (target, gas, actual.hex(), result.hex())
            count += 1

        for address, expected, gas in [
            (2, hashlib.sha256(b"abc").digest(), 72),
            (3, bytes(12) + hashlib.new("ripemd160", b"abc").digest(), 720),
            (4, b"abc", 18),
        ]:
            check(address, b"abc", gas, expected)
            check(address, b"abc", gas - 1, None)

        for address, fixture in [(1, "ecRecover"), (5, "modexp_eip2565"), (6, "bn256Add"),
                                 (7, "bn256ScalarMul"), (8, "bn256Pairing"), (9, "blake2F"),
                                 (10, "pointEvaluation")]:
            name = fixture + ".json"
            if args.fixtures:
                rows = json.loads((args.fixtures / name).read_bytes())
            else:
                with urllib.request.urlopen(GETH + name, timeout=30) as response:
                    rows = json.load(response)
            for row in rows[:2]:
                data, expected = bytes.fromhex(row["Input"]), bytes.fromhex(row["Expected"])
                check(address, data, row["Gas"], expected)
                if row["Gas"]:
                    check(address, data, row["Gas"] - 1, None)
        for address, data in [(6, b"\xff" * 64), (7, b"\xff" * 64), (8, b"x"), (9, b""), (10, bytes(192))]:
            check(address, data, 200_000, None)
        print(f"{count} Cancun precompile calls matched, covering addresses 1 through 10")


if __name__ == "__main__":
    main()
