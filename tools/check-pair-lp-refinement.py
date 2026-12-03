#!/usr/bin/env python3
"""Replay the frozen Pair LP methods and packed tuple through the original Cancun runtime."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from refinement_anchors import replay

TOOLS = Path(__file__).resolve().parent
verify = runpy.run_path(str(TOOLS / "check-scalar-refinement.py"))["verify"]
rotate = runpy.run_path(str(TOOLS / "check-skim-refinement.py"))["rename_pair_slots"]
PAIR, USER = (i.to_bytes(20, "big") for i in (0x4234, 0x254))


def source(text):
    ctor = text.index("@abi(solidity_v1)\ncontract LiquidityPair:")
    return (
        text[: text.index("def quotient")]
        + text[ctor : text.index("  action lock():")]
        + text[text.index("  action move(") : text.index("  action sendToken")]
    )


def state():
    return CancunVM.get_state_class()(
        AtomicDB(),
        ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0),
        BLANK_ROOT_HASH,
    )


def word(value):
    return value.to_bytes(32, "big")


def invoke(code, data, *, original, reserves=(9, 45, 17), value=0):
    s = state()
    s.set_code(PAIR, code)
    s.set_balance(USER, 100)
    a, b, clock = reserves
    s.set_storage(PAIR, 8 if original else 6, a | b << 112 | clock << 224)
    for base, key, amount in ((1, 21, 42), (1, 57, 99)):
        s.set_storage(
            PAIR, int.from_bytes(keccak(word(key) + word(base)), "big"), amount
        )
    outer = keccak(word(21) + word(2))
    s.set_storage(PAIR, int.from_bytes(keccak(word(57) + outer), "big"), 73)
    result = s.computation_class.apply_message(
        s,
        Message(2_000_000, PAIR, USER, value, data, code),
        BaseTransactionContext(0, USER),
    )
    return result.is_error, bytes(result.output)


def create(code, runtime, tail, value):
    s = state()
    s.set_balance(USER, 100)
    msg = Message(6_000_000, b"", USER, value, b"", code + tail, create_address=PAIR)
    out = s.computation_class.apply_create_message(
        s, msg, BaseTransactionContext(0, USER)
    )
    if out.is_error:
        assert not s.get_code(PAIR) and not any(
            s.get_storage(PAIR, i) for i in (3, 4, 5, 10)
        )
    else:
        assert s.get_code(PAIR) == runtime
    return out.is_error, [s.get_storage(PAIR, i) for i in (3, 4, 5, 10)]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("tenet", "frontend", "source", "corpus", "anchor-tools"):
        ap.add_argument("--" + arg, type=Path, required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(a.anchor_tools.resolve()))
    raw = a.corpus.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "1b3aec810792c8cb2dec4ebd6ec767b017b93d397de52a8b324a62fb40e28411"
    )
    frozen = json.loads(gzip.decompress(raw))
    original = bytes.fromhex(frozen["blobs"][frozen["runtime"]])
    assert (
        hashlib.sha256(original).hexdigest()
        == "8b5db55fa9ab3b9527508d4abe0b39eb588bf310270c8e04b3f38214e8ba63b4"
    )
    tool, frontend = a.tenet.resolve(), a.frontend.resolve()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        src, book, art = (
            work / name for name in ("pair.tenet", "lp.bendtt", "image.json")
        )
        src.write_text(source(a.source.read_text()))
        subprocess.run(
            [frontend, "prove", "--verdict", src, "-o", book],
            cwd=frontend.parents[3],
            check=True,
        )
        official = subprocess.check_output(
            [tool, "verifier", "--install"], text=True
        ).strip()
        subprocess.run([tool, "kernel", book], check=True)
        subprocess.run([official, book], check=True)
        subprocess.run([tool, "lower-book", book, "-o", art], check=True)
        d = json.loads(art.read_bytes())
        creation, runtime = (
            bytes.fromhex(d[k][2:]) for k in ("bytecode", "deployedBytecode")
        )
        verify(tool, book, work, creation, runtime, True)
        assert not replay(
            "lp",
            frozen,
            creation,
            runtime,
            storage_projection=lambda alloc: rotate(
                frozen["cases"][0]["address"], alloc
            ),
        )
        reserves = keccak(b"getReserves()")[:4]
        for vals in [(0, 0, 0), (9, 45, 17), (2**112 - 1, 2**109, 2**32 - 1)]:
            for tail in (b"", b"\xff", bytes(33)):
                for code, orig in ((runtime, False), (original, True)):
                    assert invoke(
                        code, reserves + tail, original=orig, reserves=vals
                    ) == (False, b"".join(map(word, vals)))
        for name, args, expected in [
            (b"balanceOf(address)", [21], 42),
            (b"allowance(address,address)", [21, 57], 73),
        ]:
            tag = keccak(name)[:4]
            for subset in range(2 ** len(args)):
                data = tag + b"".join(
                    word(x | ((1 << 249) if subset >> i & 1 else 0))
                    for i, x in enumerate(args)
                )
                for candidate, wanted in [
                    (data, (False, word(expected))),
                    (data + b"\xff", (False, word(expected))),
                    (data[:-1], (True, b"")),
                ]:
                    assert (
                        invoke(runtime, candidate, original=False)
                        == invoke(original, candidate, original=True)
                        == wanted
                    )
        for subset in range(8):
            clean = [21, 57, 99]
            tail = b"".join(
                word(x | (1 << 247 if subset >> i & 1 else 0))
                for i, x in enumerate(clean)
            )
            for data, value, fail in [
                (tail, 0, False),
                (tail + b"\xff", 0, False),
                (tail[:-1], 0, True),
                (tail, 1, True),
            ]:
                assert create(creation, runtime, data, value) == (
                    fail,
                    [0] * 4 if fail else clean + [1],
                )
        # Alter the actual argument mask at the first address-taking getter.
        at = runtime.index(b"\x73" + bytes([255]) * 20)
        bad = bytearray(runtime)
        bad[at + 20] = 254
        probe = keccak(b"balanceOf(address)")[:4] + word((1 << 250) + 21)
        assert invoke(bytes(bad), probe, original=False) != invoke(
            original, probe, original=True
        )
        assert creation.endswith(runtime)
        verify(tool, book, work, creation[: -len(runtime)] + bad, bytes(bad), False)
        # The emitted tuple ends with three MLOAD/MSTORE pairs followed by a
        # 96-byte return. Mutate just that site. Both candidates retain the full
        # original LP dispatcher and initializer, with the same code lengths.
        pattern = rb"(\x61..\x51\x61..\x52)(\x61..\x51\x61..\x52)(\x61..\x51\x61..\x52)\x60\x60\x61..\xf3"
        (match,) = list(re.finditer(pattern, runtime, re.DOTALL))
        assert creation.endswith(runtime)
        for kind in ("reorder", "short"):
            bad = bytearray(runtime)
            if kind == "short":
                bad[match.end() - 5] = 64
            else:
                first, second = match.start(1) + 1, match.start(2) + 1
                bad[first : first + 2], bad[second : second + 2] = (
                    bad[second : second + 2],
                    bad[first : first + 2],
                )
            assert invoke(bytes(bad), reserves, original=False) != invoke(
                original, reserves, original=True
            )
            verify(tool, book, work, creation[: -len(runtime)] + bad, bytes(bad), False)
    print(
        "All 24 published Pair LP frames matched. Dirty address heads, constructor rollback, packed reserve tuples and three independently observable bytecode mutations checked."
    )


if __name__ == "__main__":
    main()
