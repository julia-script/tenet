#!/usr/bin/env python3
"""Check empty, short, unknown and recognized fallback routes in both kernels."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
# Use the same concrete kernel representation as the frozen external receipts.
terms = runpy.run_path(str(ROOT / "tools/check-uniform-anchors.py"))
data, word, BytePool = terms["data"], terms["word"], terms["BytePool"]

SOURCE = """import Base
{policy}
contract Router:
  state:
    value: U256
{receive}  payable fallback(data: Bytes):
    do Tx<Router,Unit>:
      self.value := 2
  entry set(n: U256):
    do Tx<Router,Unit>:
      self.value := n
"""
RECEIVE = """  payable receive():
    do Tx<Router,Unit>:
      self.value := 1
"""


def check(tenet, directory, legacy, receive):
    src, book = directory / "router.tenet", directory / "router.bendtt"
    policy = "@abi(static_words=calldataload, address=low160)" if legacy else ""
    src.write_text(SOURCE.format(policy=policy, receive=RECEIVE if receive else ""))
    subprocess.run([tenet, "prove", "--verdict", src, "-o", book], check=True)
    pool = BytePool()
    # keccak256("set(uint256)")[:4]
    selector = bytes.fromhex("60fe47b1")
    cases = [
        (b"", data("Call.receive") if receive else data("Call.fallback", pool.bytes(b""))),
        (b"\x01", data("Call.fallback", pool.bytes(b"\x01"))),
        (selector[:3], data("Call.fallback", pool.bytes(selector[:3]))),
        (b"\xff" * 4 + b"abc", data("Call.fallback", pool.bytes(b"\xff" * 4 + b"abc"))),
        (selector + (7).to_bytes(32, "big"), data("Call.set", word(7, 256))),
        (selector + b"\x01", data("Call.set", word(1 << 248, 256)) if legacy else None),
    ]
    with book.open("a") as output:
        for i, (payload, selected) in enumerate(cases):
            original = pool.bytes(payload)
            pool.flush(output)
            result = data("None") if selected is None else data("Some", selected)
            output.write(f"Route{i} : {{(decode {original}) == {result} : ((Maybe -.Q2) -Call)}} = {{==}}\n")
    subprocess.run([tenet, "kernel", book], check=True)
    official = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
    subprocess.run([official, book], check=True)
    # Short nonempty calldata must reach fallback with every byte intact.
    with book.open("a") as output:
        short, empty = pool.bytes(b"\x01"), pool.bytes(b"")
        wrong = data("Some", data("Call.fallback", empty))
        output.write(f"WrongRoute : {{(decode {short}) == {wrong} : ((Maybe -.Q2) -Call)}} = {{==}}\n")
    bad = subprocess.run([tenet, "kernel", book], text=True, capture_output=True)
    assert bad.returncode and "rejected WrongRoute" in bad.stderr, bad


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", required=True, type=Path)
    tenet = args.parse_args().tenet.resolve()
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        for legacy in (False, True):
            for receive in (False, True):
                check(tenet, directory, legacy, receive)
    print("24 checked fallback routing expectations and 4 wrong-data negatives")


if __name__ == "__main__":
    main()
