#!/usr/bin/env python3
"""Check the complete Pair skim against frozen Cancun frames and an actual reentry."""

import argparse
import gzip
import json
from pathlib import Path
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

TOOLS = Path(__file__).parent
send = runpy.run_path(str(TOOLS / "check-send-refinement.py"))
word, process, verify = send["word"], send["process"], send["scalar"]["verify"]
from lowering import Code, require, selector

MASK = 2**160 - 1
RESERVE = 2**112 - 1
HOOK = """
  entry rotate(next: Address):
    do Tx<LiquidityPair,Unit>:
      self.asset1 := next
"""


def signature(name):
    return keccak(name.encode())[:4]


class Cancun(Code):
    def emit(self, expression):
        extra = {"AND": 0x16, "OR": 0x17, "ADDRESS": 0x30, "STATICCALL": 0xFA}
        if isinstance(expression, str) and expression in extra:
            self.raw.append(extra[expression])
        else:
            super().emit(expression)


def error(code, label, string):
    code.label(label)
    text = string.encode()
    data = signature("Error(string)") + word(32) + word(len(text)) + text.ljust(32, b"\0")
    for k in range(0, len(data), 32):
        code.emit(("MSTORE", 53 + k, int.from_bytes(data[k : k + 32].ljust(32, b"\0"), "big")))
    code.emit(("REVERT", 53, len(data)))


def image(runtime):
    ctor = Cancun()
    require(ctor, ("EQ", "CODESIZE", ("ADD", ("address", "end"), 96)))
    ctor.jump("bad", "CALLVALUE")
    ctor.emit(("CODECOPY", 27, ("address", "end"), 96))
    for i in range(3):
        ctor.jump("bad", ("GT", ("MLOAD", 27 + i * 32), MASK))
    for i in range(3):
        ctor.emit(("SSTORE", 3 + i, ("MLOAD", 27 + i * 32)))
    ctor.emit(("SSTORE", 10, 1))
    ctor.emit(("CODECOPY", 39, ("address", "runtime"), len(runtime)))
    ctor.emit(("RETURN", 39, len(runtime)))
    ctor.reject()
    ctor.label("runtime", False)
    ctor.raw.extend(runtime)
    ctor.label("end", False)
    return ctor.image()


def assemble(change=None, hook=False, prefix=False):
    c = Cancun()
    require(c, ("EQ", "CALLDATASIZE", 36))
    c.jump("bad", "CALLVALUE")
    arg = ("CALLDATALOAD", 4)
    sel = ("SHR", 224, ("CALLDATALOAD", 0))
    if hook:
        c.jump("rotate", ("EQ", sel, selector("rotate(address)")))
    require(c, ("EQ", sel, selector("skim(address)")))
    c.jump("bad", ("GT", arg, MASK))
    c.jump("locked", ("ISZERO", ("EQ", ("SLOAD", 10), 1)))
    c.emit(("SSTORE", 10, 0))
    if change == "early-target":
        c.emit(("MSTORE", 500, ("AND", ("SLOAD", 5), MASK)))
    for index in range(2):
        target = ("AND", ("SLOAD", 4 + index), MASK)
        if index and change == "early-target":
            target = ("MLOAD", 500)
        c.emit(("MSTORE", 17, selector("balanceOf(address)")))
        c.emit(("MSTORE", 49, "ADDRESS"))
        c.emit(("STATICCALL", "GAS", target, 45, 36, 0, 0))
        c.jump("bad", ("GT", "RETURNDATASIZE", 4096))
        c.emit(("address", ("balance", index)))
        c.emit("JUMPI")
        c.emit(("RETURNDATACOPY", 75, 0, "RETURNDATASIZE"))
        c.emit(("REVERT", 75, "RETURNDATASIZE"))
        c.label(("balance", index))
        if prefix:
            c.jump("bad", ("LT", "RETURNDATASIZE", 32))
        else:
            require(c, ("EQ", 32, "RETURNDATASIZE"))
        at = 210 + 32 * index
        c.emit(("RETURNDATACOPY", at, 0, 32))
        balance = ("MLOAD", 210 if index and change == "earlier-reply" else at)
        reserve = ("AND", ("SLOAD", 6) if not index else ("SHR", 112, ("SLOAD", 6)), RESERVE)
        c.jump("underflow", ("LT", balance, reserve))
        c.emit(("MSTORE", 25, selector("transfer(address,uint256)")))
        c.emit(("MSTORE", 57, arg))
        c.emit(("MSTORE", 89, ("SUB", balance, reserve)))
        if index and change == "missing-call":
            continue
        c.emit(("CALL", "GAS", target, 0, 53, 68, 0, 0))
        c.jump("bad", ("GT", "RETURNDATASIZE", 4096))
        c.jump("token-failure", ("ISZERO",))
        c.jump(("done", index), ("ISZERO", "RETURNDATASIZE"))
        c.jump("bad", ("LT", "RETURNDATASIZE", 32))
        c.emit(("RETURNDATACOPY", 81, 0, 32))
        c.jump("token-failure", ("ISZERO", ("MLOAD", 81)))
        c.label(("done", index))
    c.emit(("SSTORE", 10, 1))
    c.emit("STOP")
    if hook:
        c.label("rotate")
        c.jump("bad", ("GT", arg, MASK))
        c.emit(("SSTORE", 5, ("OR", ("AND", ("SLOAD", 5), 2**256 - 1 - MASK), ("AND", arg, MASK))))
        c.emit("STOP")
    error(c, "locked", "UniswapV2: LOCKED")
    error(c, "underflow", "ds-math-sub-underflow")
    error(c, "token-failure", "UniswapV2: TRANSFER_FAILED")
    c.reject()
    return c.image()


def rename_pair_slots(address, allocation):
    storage = allocation[address].get("storage", {})
    # The original includes DOMAIN_SEPARATOR and nonces at slots 3 and 4.
    # Relocate both to the two unused tail slots, preserving unrelated data.
    rotation = {3: 11, 4: 12, **{i: i - 2 for i in range(5, 13)}}
    allocation[address]["storage"] = {
        hex(rotation.get(int(k, 16), int(k, 16))): v for k, v in storage.items()
    }


def reentry(runtime, prefix=False):
    pair, owner, first, second, rotated, dst = (x.to_bytes(20, "big") for x in range(0xAB01, 0xAB07))
    state = CancunVM.get_state_class()(
        AtomicDB(), ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH
    )
    state.set_code(pair, runtime)
    state.set_storage(pair, 4, int.from_bytes(first, "big"))
    state.set_storage(pair, 5, (42 << 160) | int.from_bytes(second, "big"))
    state.set_storage(pair, 6, 40 + (70 << 112) + (97 << 224))
    state.set_storage(pair, 10, 1)
    for address, balance in ((first, 50), (second, 90), (rotated, 95)):
        c = Cancun()
        c.jump("view", ("EQ", ("SHR", 224, ("CALLDATALOAD", 0)), selector("balanceOf(address)")))
        if address == first:
            c.emit(("MSTORE", 0, selector("rotate(address)")))
            c.emit(("MSTORE", 32, int.from_bytes(rotated, "big")))
            c.emit(("CALL", "GAS", int.from_bytes(pair, "big"), 0, 28, 36, 0, 0))
            c.jump("bad", ("ISZERO",))
        c.emit("STOP")
        c.label("view")
        c.emit(("MSTORE", 0, balance))
        c.emit(("RETURN", 0, 36 if prefix else 32))
        c.reject()
        state.set_code(address, c.image())
    msg = Message(3_000_000, pair, owner, 0, signature("skim(address)") + dst.rjust(32, b"\0"), runtime)
    result = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, owner))
    assert not result.is_error and result.output == b"" and state.get_storage(pair, 10) == 1
    assert state.get_storage(pair, 5) == (42 << 160) | int.from_bytes(rotated, "big")
    children = result.children
    assert [x.msg.is_static for x in children] == [True, False, True, False]
    assert [x.msg.to for x in children] == [first, first, rotated, rotated]
    assert len(children[1].children) == 1 and children[1].children[0].msg.to == pair
    assert [x.msg.data_as_bytes for x in children] == [
        signature("balanceOf(address)") + pair.rjust(32, b"\0"),
        signature("transfer(address,uint256)") + dst.rjust(32, b"\0") + word(10),
        signature("balanceOf(address)") + pair.rjust(32, b"\0"),
        signature("transfer(address,uint256)") + dst.rjust(32, b"\0") + word(25),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "frontend", "book", "corpus", "source", "anchor-tools"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--v1", action="store_true", help="Use the two Solidity v1 query declarations")
    a = parser.parse_args()
    tool, book = a.tenet.resolve(), a.book.resolve()
    sys.path.insert(0, str(a.anchor_tools.resolve()))
    with gzip.open(a.corpus) as archive:
        frozen = json.load(archive)
    assert len(frozen["cases"]) == 11
    assert sum(len(case["children"]) for case in frozen["cases"]) == 28
    fixture = (TOOLS / "fixtures/checked-pair-skim.tenet").read_text()
    if a.v1:
        for name in ("Asset", "Factory"):
            fixture = fixture.replace("interface " + name + ":", "@abi(solidity_v1)\ninterface " + name + ":")
    raw = a.source.read_text()
    assert fixture == (
        raw[: raw.index("event Transfer{")]
        + raw[raw.index("def sub<") : raw.index("def mul<")]
        + raw[raw.index("contract LiquidityPair:") : raw.index("  view name()")]
        + raw[raw.index("  action lock():") : raw.index("  action issue(")]
        + raw[raw.index("  action sendToken(") : raw.index("  action update(")]
        + raw[raw.index("  entry skim(") : raw.index("\n  entry sync(")]
    )
    address = frozen["cases"][0]["address"]

    def project(allocation):
        rename_pair_slots(address, allocation)

    def compare(c, r):
        return replay(
            "pair-skim", frozen, c, r, nested=True, storage_projection=project, distinguish_staticcall=True
        )

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def native(book):
            out = work / "image.json"
            process(tool, ["lower-book", book, "-o", out], True)
            d = json.loads(out.read_bytes())
            return tuple(bytes.fromhex(d[k][2:]) for k in ("bytecode", "deployedBytecode"))

        c, r = native(book)
        alternate = assemble(prefix=a.v1)
        for creation, code in ((c, r), (image(alternate), alternate)):
            verify(tool, book, work, creation, code, True)
            assert not compare(creation, code)
        for change in ("earlier-reply", "missing-call"):
            altered = assemble(change, prefix=a.v1)
            assert compare(image(altered), altered), change
            verify(tool, book, work, image(altered), altered, False)
        source = work / "rotate.tenet"
        source.write_text(fixture + HOOK)
        rotated = work / "rotate.bendtt"
        subprocess.run(
            [a.frontend.resolve(), "prove", "--verdict", source, "-o", rotated],
            cwd=a.frontend.resolve().parents[3],
            check=True,
        )
        c, r = native(rotated)
        second = assemble(hook=True, prefix=a.v1)
        for creation, code in ((c, r), (image(second), second)):
            verify(tool, rotated, work, creation, code, True)
            reentry(code, prefix=a.v1)
        stale = assemble("early-target", hook=True, prefix=a.v1)
        try:
            reentry(stale, prefix=a.v1)
        except AssertionError:
            pass
        else:
            raise AssertionError("stale target survived a real token callback")
        verify(tool, rotated, work, image(stale), stale, False)
    print(
        "Both complete skim layouts matched 11 original roots and 28 child frames, plus an actual mutable reentry. "
        "Reused reply, missing transfer and stale post-callback storage were rejected."
    )


if __name__ == "__main__":
    main()
