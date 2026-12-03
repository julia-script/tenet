#!/usr/bin/env python3
"""Check full Vault calls, callback-visible storage, gas policy, and bounded replies."""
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
scalar = runpy.run_path(str(TOOLS / "check-scalar-refinement.py"))
process = runpy.run_path(str(TOOLS / "check-register-refinement.py"))["process"]
from lowering import Code, require

LIMIT = bytes.fromhex("6110003d1115")
ALTERNATE = bytes.fromhex("6110013d105b")


def word(x):
    return x.to_bytes(32, "big")


def install(runtime):
    code = Code()
    require(code, ("EQ", "CODESIZE", ("address", "end")))
    code.jump("bad", "CALLVALUE")
    code.emit(("CODECOPY", 29, ("address", "runtime"), len(runtime)))
    code.emit(("RETURN", 29, len(runtime)))
    code.reject()
    code.label("runtime", False)
    code.raw.extend(runtime)
    code.label("end", False)
    return code.image()


def altered_boundary(runtime, extra_failure_log=False):
    """Change one callback or reverted event prefix while preserving the receipt."""
    code = Code()
    ops = list(scalar["instructions"](runtime))
    for i, (pc, op, imm) in enumerate(ops):
        if op == 0x5b:
            code.label(pc)
        elif imm and i+1 < len(ops) and ops[i+1][1] in (0x56, 0x57):
            code.emit(("address", int.from_bytes(imm, "big")))
        else:
            if op == 0x5a and not extra_failure_log:
                code.emit(("MSTORE", 0x900, ("SLOAD", 17)))
                code.emit(("SSTORE", 17, 88))
            if op == 0x3e and extra_failure_log:
                code.emit(0)
                code.emit(0)
                code.raw.append(0xa0)
            code.raw.extend(bytes([op]) + imm)
            if op == 0xf1 and not extra_failure_log:
                code.emit(("SSTORE", 17, ("MLOAD", 0x900)))
    return code.image()


def withdraw(runtime, status, length, *, amount=9, funded=23, handoff_extra=5):
    sender, vault = (0xc01).to_bytes(20, "big"), (0xfeed).to_bytes(20, "big")
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    key = int.from_bytes(keccak(sender.rjust(32, b"\0") + word(1)), "big")
    for slot, value in ((0, 23), (key, 14), (17, 5)):
        state.set_storage(vault, slot, value)
    state.set_balance(vault, funded)
    state.set_balance(sender, 11)
    state.set_code(vault, runtime)
    # Arbitrary child bytes with two nonzero sentinel bytes and zero interior.
    child = Code()
    if length:
        child.emit(("MSTORE", 0, 0xcd))
        child.emit(("MSTORE", length-1, 0xa7))
    child.emit(("RETURN" if status else "REVERT", 31, length))
    state.set_code(sender, child.image())
    at_child = []
    attempted_logs = []
    class Observed(state.computation_class):
        def add_log_entry(self, account, topics, data):
            if account == vault:
                attempted_logs.append((account, topics, data))
            return super().add_log_entry(account, topics, data)

        @classmethod
        def apply_computation(cls, state, msg, tx, parent_computation=None):
            if parent_computation is not None:
                at_child.append((msg.sender, msg.storage_address, msg.code_address, msg.value,
                                 msg.data_as_bytes, msg.is_static, msg.gas,
                                 state.get_storage(vault, key), state.get_storage(vault, 0),
                                 state.get_storage(vault, 17), state.get_balance(vault),
                                 state.get_balance(sender)))
            return super().apply_computation(state, msg, tx, parent_computation)
    data = keccak(b"withdraw(uint256)")[:4] + word(amount)
    res = Observed.apply_message(state, Message(1_900_000, vault, sender, 0, data, runtime),
                                 BaseTransactionContext(0, sender))
    affordable = funded >= amount
    if affordable:
        assert len(at_child) == 1 and len(res.children) == 1
        parent, to, code, pay, args, static, gas, row, total, extra, held, got = at_child[0]
        assert (parent, to, code, pay, args, static) == (vault, sender, sender, amount, b"", False)
        assert gas > 2300
        assert (row, total, extra, held, got) == (14-amount, 23-amount, handoff_extra, funded-amount, 11+amount)
        result_bytes = res.children[0].output
        assert len(result_bytes) == length and res.children[0].is_error != status
        if length:
            assert result_bytes[-1] == 0xa7
    else:
        assert not at_child and not res.children
        result_bytes = b""
    good = affordable and status and length <= 4096
    if good:
        assert not res.is_error and not res.output
        signature = int.from_bytes(keccak(b"Withdrawn(address,uint256)"), "big")
        assert res.get_log_entries() == ((vault, (signature, int.from_bytes(sender, "big")), word(amount)),)
    else:
        assert res.is_error and type(res.error).__name__ == "Revert"
        assert res.output == (result_bytes if affordable and not status and length <= 4096 else b"")
        assert not res.get_log_entries()
    assert tuple(attempted_logs) == res.get_log_entries()
    spent = amount if good else 0
    assert (state.get_storage(vault, key), state.get_storage(vault, 0), state.get_storage(vault,17),
            state.get_balance(vault), state.get_balance(sender)) == (14-spent, 23-spent, 5, funded-spent, 11+spent)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "book", "anchors"):
        ap.add_argument("--"+name, type=Path, required=True)
    args = ap.parse_args()
    tool, book, anchors = args.tenet.resolve(), args.book.resolve(), args.anchors.resolve()
    sys.path.insert(0, str(anchors.parents[1]))
    cohorts = [read("vault", d/"vault.json.gz") for d in (anchors, anchors/"generated")]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        out = d / "image.json"
        process(tool, ["lower-book", book, "-o", out], True)
        doc = json.loads(out.read_bytes())
        assert any("same gas-forwarding policy" in assumption
                   for assumption in doc["manifest"]["assumptions"])
        c, r = (bytes.fromhex(doc[k][2:]) for k in ("bytecode", "deployedBytecode"))
        assert r.count(LIMIT) == 1
        alternate = r.replace(LIMIT, ALTERNATE)
        for creation, runtime in ((c, r), (install(alternate), alternate)):
            scalar["verify"](tool, book, d, creation, runtime, True)
            for f in cohorts:
                assert not replay("vault", f, creation, runtime, nested=True)
            for status in (True, False):
                for length in (0, 1, 31, 4095, 4096, 4097):
                    withdraw(runtime, status, length)
            withdraw(runtime, True, 0, amount=0)
            withdraw(runtime, True, 0, funded=8)
        runpy.run_path(str(TOOLS / "check-vault.py"))["exercise"]("checked-call", c, False, None)
        (call,) = [pc for pc, op, _ in scalar["instructions"](r) if op == 0xf1]
        (copy,) = [pc for pc, op, _ in scalar["instructions"](r) if op == 0x3e]
        assert r[call-1] == 0x5a
        temporary = altered_boundary(r)
        # The entire final state, output and receipt still agree. Only an
        # observer suspended at the call can distinguish this extra slot.
        withdraw(temporary, True, 0, handoff_extra=88)
        mutants = [
            (r[:call-1]+b"\x5f"+r[call:], True, 31),
            (r[:call]+b"\xf2"+r[call+1:], True, 0),
            (r.replace(LIMIT, bytes.fromhex("610fff3d1115")), True, 4096),
            (r.replace(LIMIT, bytes.fromhex("6110013d1115")), False, 4097),
            (r[:copy]+b"\x37"+r[copy+1:], False, 31),
            (temporary, True, 0),
            (altered_boundary(r, extra_failure_log=True), False, 17),
        ]
        for changed, status, length in mutants:
            try:
                withdraw(changed, status, length)
            except AssertionError:
                pass
            else:
                raise AssertionError("changed call observation unexpectedly agreed")
            scalar["verify"](tool, book, d, install(changed), changed, False)
        # Both functions have the same genuine type. Replacing the transfer
        # implementation by a pure success must invalidate its primitive pin.
        decls = book.read_text().split("\n\n")
        (i,) = [i for i,x in enumerate(decls) if x.startswith("uniform_3a_send : ")]
        header = decls[i].split(" =\n",1)[0]
        decls[i] = header + " =\n  λ-_v0 => λ_v1 => λ_v2 => (((chain_3a_Tx.pure -_v0) -Unit) (.Unit,()))"
        changed = d / "changed-send.bendtt"
        changed.write_text("\n\n".join(decls))
        process(tool, ["kernel", changed], True)
        process(tool, ["lower-book", changed, "-o", out], False, "unauthenticated")
        print("Two Vault layouts matched all 95 frozen roots and their children; "
              "28 direct reply/gas/balance cases, seven altered calls or reverted event prefixes and one changed primitive checked.")


if __name__ == "__main__":
    main()
