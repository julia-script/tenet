#!/usr/bin/env python3
"""Check two foreign Pair queries against independent Cancun executions."""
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

send = runpy.run_path(str(Path(__file__).with_name("check-send-refinement.py")))
Code, word, install, process, verify = (
    send["Code"], send["word"], send["install"], send["process"], send["scalar"]["verify"])
from lowering import require, selector

CALLER, ACCOUNT, TOKEN, FACTORY = (n.to_bytes(20, "big") for n in (0xc01, 0xbba, 0x201, 0x702))
WORD_MAX = 2**256 - 1
METHODS = (("probe()", "balanceOf(address)", TOKEN), ("fee()", "feeTo()", FACTORY))


def alternative(change=None, prefix=False):
    code = Code()
    require(code, ("EQ", "CALLDATASIZE", 4))
    code.jump("bad", "CALLVALUE")
    for method, _, _ in METHODS:
        code.jump(method, ("EQ", selector(method), ("SHR", 224, ("CALLDATALOAD", 0))))
    code.reject()
    for index, (method, signature, _) in enumerate(METHODS):
        code.label(method)
        code.emit(("MSTORE", 11, selector(signature) ^ (change == "selector" and index == 0)))
        if index == 0:
            code.raw.append(0x33 if change == "caller" else 0x30)
            code.emit(43)
            code.emit("MSTORE")
        code.emit(0)
        code.emit(0)
        code.emit(36 if index == 0 else 4)
        code.emit(39)
        if change == "mutable":
            code.emit(0)
        code.emit(("SLOAD", index ^ int(change == "receiver")))
        code.raw.append(0x73)
        code.raw.extend(b"\xff" * 20)
        code.raw.append(0x16)
        code.emit("GAS")
        code.raw.append(0xf1 if change == "mutable" else 0xfa)
        code.jump("bad", ("GT", "RETURNDATASIZE", 4096))
        code.emit(("address", method+"ok"))
        code.emit("JUMPI")
        if change != "swallow":
            code.emit(("RETURNDATACOPY", 61, 0, "RETURNDATASIZE"))
            code.emit(("REVERT", 61, "RETURNDATASIZE"))
        else:
            code.emit(("REVERT", 0, 0))
        code.label(method+"ok")
        if change == "extra-bytes" or (prefix and change != "exact-size"):
            code.jump("bad", ("LT", "RETURNDATASIZE", 32))
        else:
            require(code, ("EQ", 32, "RETURNDATASIZE"))
        code.emit(("RETURNDATACOPY", 75, 0, 32))
        if index and prefix and change != "reject-dirty":
            if change != "no-mask":
                code.emit(("MLOAD", 75))
                code.emit(2**(159 if change == "mask-159" else 160)-1)
                code.raw.append(0x16)
                code.emit(75)
                code.emit("MSTORE")
        elif index and change != "dirty-address":
            code.jump("bad", ("GT", ("MLOAD", 75), 2**160-1))
        code.emit(("RETURN", 76 if change == "wrong-result" else 75, 32))
    return code.image()


def execute(runtime, index, payload, good=True, static=False):
    context = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    state.set_code(ACCOUNT, runtime)
    for slot, address in enumerate((TOKEN, FACTORY)):
        state.set_storage(ACCOUNT, slot, (0xaabc << 160) | int.from_bytes(address, "big"))
        code = Code()
        code.emit(("CODECOPY", 7, ("address", "data"), len(payload)))
        code.emit(("RETURN" if good else "REVERT", 7, len(payload)))
        code.label("data", False)
        code.raw.extend(payload)
        state.set_code(address, code.image())
    message = Message(3_000_000, ACCOUNT, CALLER, 0, keccak(METHODS[index][0].encode())[:4], runtime, is_static=static)
    parent = state.computation_class.apply_message(state, message, BaseTransactionContext(0, CALLER))
    child, = parent.children
    assert all(state.get_storage(ACCOUNT, i) == (0xaabc << 160) | int.from_bytes(receiver, "big")
               for i, receiver in enumerate((TOKEN, FACTORY)))
    return (child.msg.is_static, child.msg.to, bytes(child.msg.data), child.msg.value,
            child.is_error, child.output, parent.is_error, parent.output, parent.get_log_entries())


def expected(index, payload, good):
    _, signature, receiver = METHODS[index]
    data = keccak(signature.encode())[:4] + (ACCOUNT.rjust(32, b"\0") if index == 0 else b"")
    clean = index == 0 or int.from_bytes(payload[:32], "big") < 2**160
    accepted = good and len(payload) == 32 and clean
    result = payload if accepted or (not good and len(payload) <= 4096) else b""
    return True, receiver, data, 0, not good, payload, not accepted, result, ()


def check_v1(tool, book, path):
    out = path / "v1-image.json"
    process(tool, ["lower-book", book, "-o", out], True)
    image = json.loads(out.read_bytes())
    creation, emitted = (bytes.fromhex(image[key][2:]) for key in ("bytecode", "deployedBytecode"))
    values = [b"", bytes(1), bytes(31), word(0), word(2**159), word(2**200 + 17),
              word(WORD_MAX), word(50) + b"tail", word(2**255 + 0x7777) + b"tail",
              bytes(4096), b"x" * 4096, b"x" * 4097]
    def oracle(index, payload, good):
        request = expected(index, payload, good)
        accepted = good and 32 <= len(payload) <= 4096
        if accepted:
            value = payload[:32] if index == 0 else bytes(12) + payload[12:32]
        else:
            value = payload if not good and len(payload) <= 4096 else b""
        return (*request[:6], not accepted, value, ())

    for candidate in (emitted, alternative(prefix=True)):
        verify(tool, book, path, creation if candidate == emitted else install(candidate), candidate, True)
        for index in range(2):
            for static in (False, True):
                for good in (False, True):
                    for payload in values:
                        assert execute(candidate, index, payload, good, static) == oracle(index, payload, good)

    for change, index, payload in (
        ("exact-size", 0, word(50) + b"tail"),
        ("reject-dirty", 1, word(2**255 + 17)),
        ("no-mask", 1, word(2**255 + 17) + b"tail"),
        ("mask-159", 1, word(2**159))
    ):
        candidate = alternative(change, prefix=True)
        assert execute(candidate, index, payload) != oracle(index, payload, True)
        verify(tool, book, path, install(candidate), candidate, False)

    decls = book.read_text().split("\n\n")
    i, = [i for i, decl in enumerate(decls) if decl.startswith("access_3a_v1__address : ")]
    decls[i] = decls[i].split(" =\n", 1)[0] + " =\n  λ_v0 => (.None,())"
    changed = path / "altered-v1.bendtt"
    changed.write_text("\n\n".join(decls))
    process(tool, ["kernel", changed], True)
    process(tool, ["lower-book", changed, "-o", out], False, "unauthenticated")
    print("Two layouts each matched 96 Solidity-v1 query runs. Four changed image policies "
          "and a changed checked decoder were refused.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "book", "solc", "frontend-tools", "source"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--v1-book", type=Path)
    args = parser.parse_args()
    tool, book = args.tenet.resolve(), args.book.resolve()
    source = args.source.read_text()
    fixture = (Path(__file__).parent/"fixtures/checked-pair-queries.tenet").read_text()
    for line in fixture.splitlines():
        if "Tx.ask(" in line:
            assert line.strip() in {x.strip() for x in source.splitlines()}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        if args.v1_book:
            check_v1(tool, args.v1_book.resolve(), path)
        out = path / "image.json"
        process(tool, ["lower-book", book, "-o", out], True)
        doc = json.loads(out.read_text())
        creation, runtime = (bytes.fromhex(doc[k][2:]) for k in ("bytecode", "deployedBytecode"))
        assert any("gas-forwarding policy" in x for x in doc["manifest"]["assumptions"])
        sys.path.insert(0, str(args.frontend_tools.resolve()))
        ref = runpy.run_path(str(args.frontend_tools/"check-pair-queries.py"))
        solidity = ref["runtime"](args.solc.resolve(), path)
        samples = [b"", b"x", b"x"*31, word(0), word(2**160-1), word(2**160), word(WORD_MAX),
                   b"a"*33, b"z"*4096, b"z"*4097]
        for candidate in (runtime, alternative()):
            verify(tool, book, path, creation if candidate == runtime else install(candidate), candidate, True)
            for index in range(2):
                for good in (False, True):
                    for static in (False, True):
                        for payload in samples:
                            check = expected(index, payload, good)
                            assert execute(candidate, index, payload, good, static) == check
                            # Solidity permits a trailing tail and has its own large-returndata
                            # policy. Compare the exact-ABI common cases against solc.
                            if len(payload) <= 32:
                                assert execute(solidity, index, payload, good, static) == check
        for change, index, payload, good in (
                ("selector",0,word(42),True), ("receiver",1,word(42),True),
                ("caller",0,word(42),True), ("mutable",0,word(42),True),
                ("dirty-address",1,word(2**160),True), ("wrong-result",0,word(42),True),
                ("swallow",0,b"reason",False), ("extra-bytes",0,word(42)+b"x",True)):
            changed = alternative(change)
            assert execute(changed,index,payload,good) != expected(index,payload,good), change
            verify(tool,book,path,install(changed),changed,False)
        decls = book.read_text().split("\n\n")
        (i,) = [i for i,d in enumerate(decls) if d.startswith("runtime_3a_address__result : ")]
        header = decls[i].split(" =\n",1)[0]
        decls[i] = header + " =\n  λ_v0 => (.None,())"
        altered = path/"altered.bendtt"
        altered.write_text("\n\n".join(decls))
        process(tool, ["kernel", altered], True)
        process(tool, ["lower-book", altered, "-o", out], False, "unauthenticated")
    print("Two layouts each matched 80 typed STATICCALL runs. Solidity agreed on the common exact ABI. "
          "Eight changed images and a changed checked decoder were refused.")


if __name__ == "__main__":
    main()
