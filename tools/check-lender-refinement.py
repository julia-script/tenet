#!/usr/bin/env python3
"""Check the lender's transient lock and balance settlement under Cancun callbacks."""

import argparse
import json
from pathlib import Path
import runpy
import re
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

TOOLS = Path(__file__).resolve().parent
send = runpy.run_path(str(TOOLS / "check-send-refinement.py"))
from lowering import require, selector
from refinement_anchors import replay, read


class Code(send["Code"]):
    def emit(self, expr):
        extra = {"TLOAD": 0x5C, "TSTORE": 0x5D, "SELFBALANCE": 0x47}
        if isinstance(expr, str) and expr in extra:
            self.raw.append(extra[expr])
        else:
            super().emit(expr)


word = send["word"]
LENDER, OWNER, BORROWER = (i.to_bytes(20, "big") for i in range(0x791, 0x794))
LOAN = keccak(b"loan(address,uint256)")[:4]
REPAY = keccak(b"repay()")[:4]
LOCKED = keccak(b"Locked()")[:4]
UNDERPAID = keccak(b"Underpaid(uint256,uint256)")[:4]


def alternate(change=None):
    c = Code()
    c.jump("repay", ("EQ", ("SHR", 224, ("CALLDATALOAD", 0)), selector("repay()")))
    require(c, ("EQ", ("SHR", 224, ("CALLDATALOAD", 0)), selector("loan(address,uint256)")))
    c.jump("bad", "CALLVALUE")
    require(c, ("EQ", "CALLDATASIZE", 68))
    to = ("CALLDATALOAD", 4)
    amount = ("CALLDATALOAD", 36)
    c.jump("bad", ("GT", to, 2**160 - 1))
    load, store = ("SLOAD", "SSTORE") if change == "persistent" else ("TLOAD", "TSTORE")
    c.emit(("MSTORE", 99, (load, 0)))
    c.jump("locked", ("GT", ("MLOAD", 99), 0))
    c.emit(("MSTORE", 131, "SELFBALANCE"))
    c.emit((store, 0, 0 if change == "open-call" else 1))
    c.emit(("CALL", "GAS", to, amount, 0, 0, 0, 0))
    c.jump("bad", ("GT", "RETURNDATASIZE", 4096))
    c.emit(("address", "paid"))
    c.emit("JUMPI")
    c.emit(("RETURNDATACOPY", 23, 0, "RETURNDATASIZE"))
    c.emit(("REVERT", 23, "RETURNDATASIZE"))
    c.label("paid")
    before = ("MLOAD", 131)
    after = before if change == "stale-balance" else "SELFBALANCE"
    c.jump("short", ("LT", after, before))
    if change != "leave-held":
        c.emit((store, 0, ("MLOAD", 99)))
    c.emit("STOP")
    c.label("repay")
    require(c, ("EQ", "CALLDATASIZE", 4))
    c.emit("STOP")
    c.label("locked")
    c.emit(("MSTORE", 33, int.from_bytes(LOCKED, "big")))
    c.emit(("REVERT", 61, 4))
    c.label("short")
    c.emit(("MSTORE", 51, int.from_bytes(UNDERPAID, "big")))
    c.emit(("MSTORE", 83, after if change == "reason-order" else before))
    c.emit(("MSTORE", 115, before if change == "reason-order" else after))
    c.emit(("REVERT", 79, 68))
    c.reject()
    return c.image()


def frame(runtime, held=0, paid=11, borrowed=11):
    initial = 100
    s = CancunVM.get_state_class()(
        AtomicDB(), ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH
    )
    s.set_code(LENDER, runtime)
    s.set_balance(LENDER, initial)
    s.set_balance(BORROWER, 20)
    s.set_storage(LENDER, 0, 0x55)
    s.set_transient_storage(LENDER, 0, word(held) if held else b"")
    child = Code()
    child.emit(("MSTORE", 0, int.from_bytes(LOAN, "big")))
    child.emit(("MSTORE", 32, int.from_bytes(BORROWER, "big")))
    child.emit(("MSTORE", 64, 0))
    # A zero-amount loan still tests held at entry. If a changed parent leaves
    # it open, bound this test's callback depth at the inner transaction.
    child.emit(("CALL", 70_000, int.from_bytes(LENDER, "big"), 0, 28, 68, 0, 0))
    child.emit("POP")
    child.emit(("MSTORE", 0, int.from_bytes(REPAY, "big")))
    child.emit(("CALL", "GAS", int.from_bytes(LENDER, "big"), paid, 28, 4, 0, 0))
    child.emit("POP")
    child.emit("STOP")
    s.set_code(BORROWER, child.image())
    data = LOAN + BORROWER.rjust(32, b"\0") + word(borrowed)
    root = s.computation_class.apply_message(
        s, Message(1_500_000, LENDER, OWNER, 0, data, runtime), BaseTransactionContext(0, OWNER)
    )
    first = root.children[0] if root.children else None
    nested = [(x.is_error, bytes(x.output)) for x in first.children] if first else []
    return (
        root.is_error,
        bytes(root.output),
        s.get_storage(LENDER, 0),
        int.from_bytes(s.get_transient_storage(LENDER, 0), "big"),
        s.get_balance(LENDER),
        nested,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("tenet", "book", "proof", "anchors"):
        p.add_argument("--" + k, required=True, type=Path)
    a = p.parse_args()
    tool, book, proof = a.tenet.resolve(), a.book.resolve(), a.proof.resolve()
    anchors = a.anchors.resolve()
    sys.path.insert(0, str(anchors.parents[1]))
    corpora = [read("flash-loan", d / "flash-loan.json.gz") for d in (anchors, anchors / "generated")]
    assert [len(f["cases"]) for f in corpora] == [11, 25]
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)

        def compiled(b):
            out = work / "out.json"
            subprocess.run([tool, "lower-book", b, "-o", out], check=True, timeout=600)
            doc = json.loads(out.read_bytes())
            return tuple(bytes.fromhex(doc[k][2:]) for k in ("bytecode", "deployedBytecode"))

        creation, runtime = compiled(book)
        # The whole author proof graph selects exactly the same source module.
        assert compiled(proof) == (creation, runtime)
        alt = alternate()
        for c, r in ((creation, runtime), (send["install"](alt), alt)):
            send["scalar"]["verify"](tool, book, work, c, r, True)
            for f in corpora:
                assert not replay("lender", f, c, r, nested=True)
            for paid in (0, 10, 11, 15):
                failed = paid < 11
                reason = UNDERPAID + word(100) + word(89 + paid) if failed else b""
                assert frame(r, paid=paid) == (
                    failed,
                    reason,
                    0x55,
                    0,
                    100 if failed else 89 + paid,
                    [(True, LOCKED), (False, b"")],
                )
            assert frame(r, held=1) == (True, LOCKED, 0x55, 1, 100, [])
        for change, paid in (
            ("persistent", 11),
            ("stale-balance", 0),
            ("reason-order", 0),
            ("open-call", 11),
            ("leave-held", 11),
        ):
            changed = alternate(change)
            assert frame(changed, paid=paid) != frame(alt, paid=paid), change
            send["scalar"]["verify"](tool, book, work, send["install"](changed), changed, False)
        defs = book.read_text().strip().split("\n\n")
        (ix,) = [i for i, d in enumerate(defs) if d.startswith("clear__transient :")]
        defs[ix] = defs[ix].split(" =\n", 1)[0] + " =\n  λ_v0 => _v0"
        changed = work / "bad-clear.bendtt"
        # Remove proof declarations that cite the changed reset. Its new body
        # must still type-check before physical projection independently refuses it.
        removed = {"clear__transient"}
        kept = []
        for declaration in defs:
            name, rest = declaration.split(" : ", 1)
            if name != "clear__transient" and removed.intersection(
                re.findall(r"(?<![.\w])([A-Za-z_]\w*(?:\.\w+)*)", rest)
            ):
                removed.add(name.removeprefix("opaque "))
            else:
                kept.append(declaration)
        changed.write_text("\n\n".join(kept))
        send["process"](tool, ["kernel", changed], True)
        send["process"](tool, ["lower-book", changed, "-o", work / "bad.json"], False, "unsupported")
    print(
        "Both complete lender layouts matched 36 frozen roots and their children. Nested "
        "reentry, exact and deficient repayment, overpayment, bank isolation and five altered images checked."
    )


if __name__ == "__main__":
    main()
