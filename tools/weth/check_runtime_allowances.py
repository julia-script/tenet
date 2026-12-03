#!/usr/bin/env python3
"""Compare compiled WETH approvals and physical allowance writes to the pinned WETH9 runtime."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from unittest.mock import patch

from eth.vm.message import Message
from eth_hash.auto import keccak

HERE = Path(__file__).resolve().parent
ROUTES = runpy.run_path(str(HERE / "check_runtime_routes.py"))
word, selector = ROUTES["word"], ROUTES["selector"]


def observe(artifact, base):
    state, account, first, tx, vm, code = ROUTES["deploy"](artifact, reject_trailing=False)
    senders = (first, bytes(20), bytes.fromhex("e1" * 20))
    numbers = [int.from_bytes(addr, "big") for addr in senders]
    keys = [int.from_bytes(keccak(word(spender) + keccak(word(owner) + word(base))), "big")
            for owner in numbers for spender in numbers]
    results = []

    def call(sender, data, static=False, value=0):
        state.set_balance(sender, 10**12)
        result = vm.apply_message(state, Message(500_000, account, sender, value, data, code, is_static=static), tx)
        status = type(result.error).__name__ if result.is_error else "success"
        results.append((status, result.output, result.get_log_entries(), tuple(state.get_storage(account, k) for k in keys)))

    approve, allowance = selector("approve(address,uint256)"), selector("allowance(address,address)")
    for i, sender in enumerate(senders):
        for j, spender in enumerate(numbers):
            owner = numbers[i]
            n = 2**256 - 1 if i == j else 19 + j + i
            call(sender, approve + word(spender) + word(n))
            call(sender, allowance + word(owner) + word(spender))
            call(sender, allowance + word(spender) + word(owner))
            call(sender, approve + word(spender) + word(0), static=True)
            call(sender, approve + word(spender) + word(0), value=1)
            call(sender, approve + word(2**248 | spender) + word(n) + b"tail")
            call(sender, allowance + word(owner) + word(2**248 | spender) + b"tail")
    call(first, approve)
    call(first, approve + word(numbers[0]) + b"\xff")
    call(first, allowance + word(numbers[0]))
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tenet", required=True, type=Path)
    p.add_argument("--source", required=True, type=Path)
    args = p.parse_args()
    raw = args.source.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == ROUTES["helpers"]["FROZEN"]
    source = raw.decode()
    source = source[:source.index("  entry withdraw(")] + source[source.index("  entry approve("):source.index("  action move(")]
    corpus = json.loads(gzip.decompress((HERE / "ds-weth9.json.gz").read_bytes()))
    blobs = corpus["blobs"]
    reference = {field: "0x" + blobs[corpus[key]] for field, key in (("bytecode", "creation"), ("deployedBytecode", "runtime"))}
    for key in ("creation", "runtime"):
        assert hashlib.sha256(bytes.fromhex(blobs[corpus[key]])).hexdigest() == corpus[key]
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        tool = args.tenet.resolve()
        verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
        with patch.dict(os.environ, {"PATH": "/nonexistent", "HOME": work, "TENET_BENDTT": verifier}, clear=True):
            artifact, _ = ROUTES["build"](root / "weth", source, tool)
        result = observe(artifact, 1)
        assert result == observe(reference, 4)
        assert any(r[0] == "WriteProtection" for r in result) and any(r[0] == "Revert" for r in result)
        assert any(r[2] for r in result) and any(any(r[3]) for r in result)
    print(f"Matched the pinned WETH9 runtime on {len(result)} approval/getter calls, logs and nine nested allowance cells.")


if __name__ == "__main__":
    main()
