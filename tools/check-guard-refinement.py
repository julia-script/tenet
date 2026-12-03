#!/usr/bin/env python3
"""Replay the original bounded constructor and checked Vault deposit in Cancun."""
import argparse
import json
from pathlib import Path
import runpy
import sys
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from refinement_anchors import read, replay

TOOLS = Path(__file__).parent
ctor = runpy.run_path(str(TOOLS / "check-constructor-refinement.py"))
scalar, process, word = ctor["scalar"], ctor["process"], ctor["word"]
Code, require = ctor["Code"], ctor["require"]
MAX = 2**256 - 1
LIMIT_ERROR = int.from_bytes(keccak(b"AboveLimit(uint256,uint256)")[:4], "big")
DEPOSIT = keccak(b"deposit()")[:4]
PANIC = bytes.fromhex("4e487b71") + word(17)


def alternate_cap(runtime, change=None):
    init = Code()
    require(init, ("EQ", "CODESIZE", ("ADD", ("address", "args"), 64)))
    init.emit(("CODECOPY", 17, ("address", "args"), 64))
    amount, limit = ("MLOAD", 17), ("MLOAD", 49)
    # Successful state is independent of whether this store precedes the guard.
    init.jump("error", ("LT" if change == "inverted" else "GT", amount, limit))
    for slot, value in enumerate((amount, limit, "CALLVALUE")):
        init.emit(("SSTORE", slot, value))
    init.emit(("CODECOPY", 13, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 13, len(runtime)))
    init.label("error")
    init.emit(("MSTORE", 99, LIMIT_ERROR + (change == "selector")))
    init.emit(("MSTORE", 131, limit if change == "swapped" else amount))
    init.emit(("MSTORE", 163, amount if change == "swapped" else limit))
    init.emit(("REVERT", 127, 67 if change == "size" else 68))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("args", False)
    return init.image()


def cap_cohorts(anchors):
    out = []
    for d in (anchors, anchors / "generated"):
        f = read("guarded-init", d / "guarded-init.json.gz")
        frames = []
        for root in f["cases"]:
            if not root["children"]:
                if root["kind"] == "create" or root["code"] == f["runtime"]:
                    frames.append(root)
            for child in root["children"]:
                if child["kind"] == "create" and "constructor_args" in child:
                    frames.append(child | {"environment": root["environment"]})
        out.append(f | {"cases": frames})
    return out


def deposit_cases(runtime):
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    who, addr = (0xed).to_bytes(20, "big"), (0xae).to_bytes(20, "big")
    tx = BaseTransactionContext(0, who)
    key = int.from_bytes(keccak(who.rjust(32, b"\0") + word(1)), "big")
    other_key = int.from_bytes(keccak(word(99) + word(1)), "big")
    topic = (int.from_bytes(keccak(b"Deposited(address,uint256)"), "big"), int.from_bytes(who, "big"))
    for row, total, pay, static in (
        (MAX-4, 5, 5, False), (5, MAX-4, 5, False), (MAX, MAX, 1, False),
        (MAX-5, MAX-5, 5, False), (MAX, MAX, 0, False), (MAX, MAX, 0, True)):
        state.set_balance(who, 100)
        state.set_balance(addr, 4)
        state.set_storage(addr, key, row)
        state.set_storage(addr, 0, total)
        state.set_storage(addr, other_key, 71)
        result = state.computation_class.apply_message(state, Message(
            1_000_000, addr, who, pay, DEPOSIT, runtime, is_static=static), tx)
        if row + pay > MAX or total + pay > MAX:
            assert result.is_error and type(result.error).__name__ == "Revert" and result.output == PANIC
        elif static:
            assert result.is_error and type(result.error).__name__ == "WriteProtection" and not result.output
        else:
            assert not result.is_error and not result.output
        if result.is_error:
            assert result.get_log_entries() == ()
            assert state.get_storage(addr, key) == row and state.get_storage(addr, 0) == total
            assert state.get_balance(who) == 100 and state.get_balance(addr) == 4
        else:
            assert result.get_log_entries() == ((addr, topic, word(pay)),)
            assert state.get_storage(addr, key) == row+pay and state.get_storage(addr, 0) == total+pay
            assert state.get_balance(who) == 100-pay and state.get_balance(addr) == 4+pay
        assert state.get_storage(addr, other_key) == 71


def ordered_cases(runtime):
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    sender, account = (0x91).to_bytes(20, "big"), (0x92).to_bytes(20, "big")
    selector = keccak(b"spend(uint256,uint256)")[:4]
    error = keccak(b"TooLarge(uint256,uint256)")[:4]
    tx = BaseTransactionContext(0, sender)
    # The two failing tests have different errors. In static mode the store
    # between them faults before a later subtraction underflow is observable.
    for before, want, limit in ((4, 9, 7), (4, 9, 10), (10, 9, 9), (0, 0, 0)):
        for static in (False, True):
            state.set_storage(account, 0, before)
            data = selector + word(want) + word(limit)
            result = state.computation_class.apply_message(state, Message(
                700_000, account, sender, 0, data, runtime, is_static=static), tx)
            if want > limit:
                assert result.is_error and type(result.error).__name__ == "Revert"
                assert result.output == error + word(want) + word(limit)
            elif static:
                assert result.is_error and type(result.error).__name__ == "WriteProtection"
            elif before < want:
                assert result.is_error and type(result.error).__name__ == "Revert" and result.output == PANIC
            else:
                assert not result.is_error and not result.output
            assert state.get_storage(account, 0) == (before if result.is_error else before-want)


def declaration(book, name):
    return next(d for d in book.read_text().split("\n\n") if d.startswith(name+" : "))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("tenet", "cap", "deposit", "vault", "anchors", "ordered"):
        ap.add_argument("--"+arg, type=Path, required=True)
    args = ap.parse_args()
    tool, cap, deposit, vault, anchors, ordered = [getattr(args, name).resolve() for name in
                                          ("tenet", "cap", "deposit", "vault", "anchors", "ordered")]
    sys.path.insert(0, str(anchors.parents[1]))
    for name in ("action.deposit", "Vault.read.deposits", "Vault.write.deposits", "Vault.write.owed"):
        assert declaration(vault, name) == declaration(deposit, name), name
    caps = cap_cohorts(anchors)
    vaults = []
    for d in (anchors, anchors / "generated"):
        f = read("vault", d / "vault.json.gz")
        vaults.append(f | {"cases": [c for c in f["cases"] if c["kind"] == "call" and
                                     c["code"] == f["runtime"] and f["blobs"][c["data"]].startswith(DEPOSIT.hex())]})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        candidate = path / "image.json"
        def image(book):
            process(tool, ["lower-book", book, "-o", candidate], True)
            doc = json.loads(candidate.read_bytes())
            c, r = (bytes.fromhex(doc[key][2:]) for key in ("bytecode", "deployedBytecode"))
            scalar["verify"](tool, book, path, c, r, True)
            return c, r
        c, r = image(cap)
        alt = alternate_cap(r)
        assert c != alt
        scalar["verify"](tool, cap, path, alt, r, True)
        for creation in (alt, c):
            for cohort in caps:
                assert not replay("guarded-init", cohort, creation, r)
        for mutation in ("inverted", "selector", "swapped", "size"):
            altered = alternate_cap(r, mutation)
            assert any(replay("guarded-init", cohort, altered, r) for cohort in caps), mutation
            scalar["verify"](tool, cap, path, altered, r, False)
        c, r = image(deposit)
        for cohort in vaults:
            assert not replay("vault", cohort, c, r)
        deposit_cases(r)
        guards = [(pc, op) for pc, op, _ in scalar["instructions"](r) if op == 0x10]
        assert len(guards) == 2
        for pc, _ in guards:
            changed = r[:pc] + b"\x11" + r[pc+1:]
            try:
                deposit_cases(changed)
            except AssertionError:
                pass
            else:
                raise AssertionError("changed overflow comparison was unobservable")
            scalar["verify"](tool, deposit, path, c[:-len(r)] + changed, changed, False)
        _, rr = image(ordered)
        ordered_cases(rr)
        # Replace the panic implementation with an empty revert payload, a
        # well-typed change that disagrees with Solidity Panic(0x11).
        panic = declaration(deposit, "runtime_3a_panic")
        altered = panic.split(" =\n", 1)[0] + " =\n  (.Nil,())"
        tampered = path / "different-panic.bendtt"
        tampered.write_text(deposit.read_text().replace(panic, altered))
        process(tool, ["kernel", tampered], True)
        process(tool, ["lower-book", tampered, "-o", candidate], False, "unauthenticated")
        print(f"Two constructor layouts each matched {sum(len(f['cases']) for f in caps)} frozen frames. "
              f"Deposit matched {sum(len(f['cases']) for f in vaults)} frozen frames and six boundary cases. "
              "Eight ordered static/ordinary forms matched. Six bytecode mutations and one changed proof primitive rejected.")


if __name__ == "__main__":
    main()
