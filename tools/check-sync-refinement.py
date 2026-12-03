#!/usr/bin/env python3
"""Check both price-update branches against the published Uniswap Pair."""

import argparse
import gzip
import json
from pathlib import Path
import runpy
import sys
import tempfile

from eth_hash.auto import keccak
from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from refinement_anchors import replay

TOOLS = Path(__file__).resolve().parent
skim = runpy.run_path(str(TOOLS / "check-skim-refinement.py"))
from lowering import require, selector

LOW112 = 2**112 - 1
LOW32 = 2**32 - 1
U256 = 2**256 - 1
TOPIC = int.from_bytes(keccak(b"Sync(uint112,uint112)"), "big")


class Code(skim["Cancun"]):
    def emit(self, expression):
        extra = {"TIMESTAMP": 0x42, "DIV": 0x04, "LOG1": 0xA1, "SHL": 0x1B, "MUL": 0x02}
        if isinstance(expression, str) and expression in extra:
            self.raw.append(extra[expression])
        else:
            super().emit(expression)


def assemble(change=None):
    c = Code()
    require(c, ("EQ", "CALLDATASIZE", 4))
    c.jump("bad", "CALLVALUE")
    require(c, ("EQ", ("SHR", 224, ("CALLDATALOAD", 0)), selector("sync()")))
    c.jump("locked", ("ISZERO", ("EQ", ("SLOAD", 10), 1)))
    c.emit(("SSTORE", 10, 0))
    balances = (("MLOAD", 258), ("MLOAD", 310))
    for index, dst in enumerate((258, 310)):
        c.emit(("MSTORE", 17, selector("balanceOf(address)")))
        c.emit(("MSTORE", 49, "ADDRESS"))
        c.emit(("STATICCALL", "GAS", ("AND", ("SLOAD", 4 + index), 2**160 - 1), 45, 36, 0, 0))
        c.jump("bad", ("GT", "RETURNDATASIZE", 4096))
        c.emit(("address", index))
        c.emit("JUMPI")
        c.emit(("RETURNDATACOPY", 65, 0, "RETURNDATASIZE"))
        c.emit(("REVERT", 65, "RETURNDATASIZE"))
        c.label(index)
        c.jump("bad", ("LT", "RETURNDATASIZE", 32))
        c.emit(("RETURNDATACOPY", dst, 0, 32))
    within = [("ISZERO", ("GT", b, LOW112)) for b in balances]
    c.jump("overflow", ("ISZERO", ("AND", *within)))
    old = ("SLOAD", 6)
    r0 = ("AND", old, LOW112)
    r1 = ("AND", ("SHR", 112, old), LOW112)
    old_time = ("AND", ("SHR", 224, old), LOW32)
    now = ("AND", "TIMESTAMP", LOW32)
    elapsed = ("AND", ("SUB", now, old_time), LOW32 if change != "elapsed31" else LOW32 >> 1)
    nonzero = lambda v: ("ISZERO", ("ISZERO", v))
    adjust = ("AND", ("AND", nonzero(elapsed), nonzero(r0)), nonzero(r1))
    c.jump("updated", ("ISZERO", adjust))
    for price, numerator, denominator in ((7, r1, r0), (8, r0, r1)):
        c.jump("bad", ("ISZERO", denominator))
        shift = 111 if change == "price-shift" and price == 8 else 112
        ratio = ("DIV", ("SHL", shift, numerator), denominator)
        c.emit(("SSTORE", price, ("ADD", ("SLOAD", price), ("MUL", ratio, elapsed))))
    c.label("updated")
    for offset, mask, value in ((0, LOW112, balances[0]), (112, LOW112, balances[1]), (224, LOW32, now)):
        masked = ("AND", value, mask)
        positioned = ("SHL", offset, masked) if offset else masked
        if offset == 224 and change == "timestamp-position":
            positioned = ("SHL", 223, masked)
        c.emit(("SSTORE", 6, ("OR", ("AND", ("SLOAD", 6), U256 ^ (mask << offset)), positioned)))
    # The checked source stores each narrowed word, then emits its two fields.
    c.emit(("MSTORE", 83, ("AND", balances[1 if change == "log-order" else 0], LOW112)))
    c.emit(("MSTORE", 115, ("AND", balances[0 if change == "log-order" else 1], LOW112)))
    if change == "early-unlock":
        c.emit(("SSTORE", 10, 1))
    c.emit(("LOG1", 83, 64, TOPIC))
    c.emit(("SSTORE", 10, 1))
    c.emit("STOP")
    skim["error"](c, "locked", "UniswapV2: LOCKED")
    skim["error"](c, "overflow", "UniswapV2: OVERFLOW")
    c.reject()
    return c.image()


def clock_case(runtime):
    # Exercise an elapsed value whose top bit is set and observe the lock at LOG1.
    account, owner, first, second = (n.to_bytes(20, "big") for n in range(0x910, 0x914))
    timestamp = 2**32 + 2**31 + 17
    state_cls = CancunVM.get_state_class()
    base = state_cls.computation_class
    observed = []

    def at_log(computation):
        observed.append(computation.state.get_storage(account, 10))
        return base.opcodes[0xA1](computation=computation)

    class Watched(base):
        opcodes = {**base.opcodes, 0xA1: at_log}

    class State(state_cls):
        computation_class = Watched

    context = ExecutionContext(bytes(20), timestamp, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = State(AtomicDB(), context, BLANK_ROOT_HASH)
    state.set_code(account, runtime)
    for i, address in enumerate((first, second)):
        token = Code()
        token.emit(("MSTORE", 0, 42 + i))
        token.emit(("RETURN", 0, 36))
        state.set_code(address, token.image())
        state.set_storage(account, 4 + i, int.from_bytes(address, "big"))
    state.set_storage(account, 6, 4 | (9 << 112) | (7 << 224))
    state.set_storage(account, 7, U256 - 5)
    state.set_storage(account, 10, 1)
    calldata = keccak(b"sync()")[:4]
    result = Watched.apply_message(
        state, Message(3_000_000, account, owner, 0, calldata, runtime), BaseTransactionContext(0, owner)
    )
    assert not result.is_error and len(result.children) == 2
    return observed, [state.get_storage(account, k) for k in (6, 7, 8, 10)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("tenet", "book", "source", "corpus", "anchor-tools"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    with gzip.open(args.corpus) as archive:
        frozen = json.load(archive)
    assert len(frozen["cases"]) == 14 and sum(len(c["children"]) for c in frozen["cases"]) == 22
    raw = args.source.read_text()

    def part(a, b):
        start = raw.index(a)
        return raw[start : raw.index(b, start)]

    source = (
        raw[: raw.index("event Transfer{")]
        + part("event Sync{", "\n\n")
        + "\n\n"
        + part("def quotient", "def sqrt")
        + part("contract LiquidityPair:", "  view name()")
        + part("  action lock():", "  action issue(")
        + part("  action update(", "  action mintFee(")
        + raw[raw.index("  entry sync(") :]
    )
    assert source.rstrip() + "\n" == (TOOLS / "fixtures/checked-pair-sync.tenet").read_text()

    def project(alloc):
        skim["rename_pair_slots"](frozen["cases"][0]["address"], alloc)

    def check(c, r):
        return replay(
            "sync", frozen, c, r, nested=True, storage_projection=project, distinguish_staticcall=True
        )

    tool, book = args.tenet.resolve(), args.book.resolve()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        out = work / "image.json"
        skim["process"](tool, ["lower-book", book, "-o", out], True)
        d = json.loads(out.read_bytes())
        c, r = (bytes.fromhex(d[k][2:]) for k in ("bytecode", "deployedBytecode"))
        other = assemble()
        for creation, runtime in ((c, r), (skim["image"](other), other)):
            assert not check(creation, runtime)
            elapsed = 2**31 + 10
            assert clock_case(runtime) == (
                [0],
                [
                    42 | (43 << 112) | ((2**31 + 17) << 224),
                    (U256 - 5 + ((9 << 112) // 4) * elapsed) & U256,
                    ((4 << 112) // 9) * elapsed,
                    1,
                ],
            )
            skim["verify"](tool, book, work, creation, runtime, True)
        for change in ("price-shift", "timestamp-position", "log-order", "early-unlock", "elapsed31"):
            changed = assemble(change)
            if change in ("early-unlock", "elapsed31"):
                assert clock_case(changed) != clock_case(r), change
            else:
                assert check(skim["image"](changed), changed), change
            skim["verify"](tool, book, work, skim["image"](changed), changed, False)
        decls = book.read_text().split("\n\n")
        (i,) = [i for i, d in enumerate(decls) if d.startswith("shifts_3a_left : ")]
        decls[i] = decls[i].split(" =\n", 1)[0] + " =\n  λ_v0 => λ_v1 => _v0"
        changed_book = work / "changed-shift.bendtt"
        changed_book.write_text("\n\n".join(decls))
        skim["process"](tool, ["kernel", changed_book], True)
        skim["process"](tool, ["lower-book", changed_book, "-o", out], False, "unauthenticated")
    print(
        "Both complete sync layouts matched 14 original roots and 22 child frames; "
        "changed price, timestamp, log and event-time lock were refused."
    )


if __name__ == "__main__":
    main()
