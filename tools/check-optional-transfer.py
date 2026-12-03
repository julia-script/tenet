#!/usr/bin/env python3
"""Compare checked token transfers with the published Pair's actual child on Cancun."""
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

TOOLS = Path(__file__).parent
send = runpy.run_path(str(TOOLS / "check-send-refinement.py"))
Code, word, install, process, verify = (
    send["Code"], send["word"], send["install"], send["process"], send["scalar"]["verify"])
from lowering import require, selector

PAIR, OWNER, DST, TOKEN = (n.to_bytes(20, "big") for n in range(0xc001, 0xc005))
AMOUNT = 12345
PROBE = keccak(b"probe(address,address,uint256)")[:4]
TRANSFER = keccak(b"transfer(address,uint256)")[:4]
TEXT = b"UniswapV2: TRANSFER_FAILED"
REASON = keccak(b"Error(string)")[:4] + word(32) + word(len(TEXT)) + TEXT.ljust(32, b"\0")


def alternative(change=None):
    code = Code()
    require(code, ("EQ", "CALLDATASIZE", 100))
    require(code, ("EQ", selector("probe(address,address,uint256)"), ("SHR", 224, ("CALLDATALOAD", 0))))
    code.jump("bad", "CALLVALUE")
    for k in (36, 4):
        code.jump("bad", ("SHR", 160, ("CALLDATALOAD", k)))
    code.emit(("MSTORE", 9, int.from_bytes(TRANSFER, "big") ^ int(change == "selector")))
    code.emit(("MSTORE", 41, ("CALLDATALOAD", 4 if change == "recipient" else 36)))
    code.emit(("MSTORE", 73, ("CALLDATALOAD", 36 if change == "quantity" else 68)))
    code.emit(0)
    code.emit(0)
    code.emit(68)
    code.emit(37)
    if change != "static":
        code.emit(0)
    code.emit(("CALLDATALOAD", 36 if change == "target" else 4))
    code.emit("GAS")
    code.raw.append(0xfa if change == "static" else 0xf1)
    code.jump("bad", ("GT", "RETURNDATASIZE", 4095 if change == "limit" else 4096))
    code.emit(("address", "success"))
    code.emit("JUMPI")
    if change == "bubble":
        code.emit(("RETURNDATACOPY", 11, 0, "RETURNDATASIZE"))
        code.emit(("REVERT", 11, "RETURNDATASIZE"))
    code.label("token-failure")
    reason = REASON if change != "reason" else REASON[:70] + bytes((REASON[70] ^ 1,)) + REASON[71:]
    for k in range(0, len(reason), 32):
        code.emit(("MSTORE", 101+k, int.from_bytes(reason[k:k+32].ljust(32, b"\0"), "big")))
    code.emit(("REVERT", 101, len(reason)))
    code.label("success")
    code.jump("done", ("ISZERO", "RETURNDATASIZE"))
    code.jump("bad", ("LT", "RETURNDATASIZE", 32))
    code.emit(("RETURNDATACOPY", 57, 0, 32))
    code.jump("done", ("EQ", ("MLOAD", 57), 1) if change == "only-one" else ("MLOAD", 57))
    code.jump("token-failure")
    code.label("done")
    code.emit("STOP")
    code.reject()
    return code.image()


def execute(runtime, reply, bad, static=False, writes=False):
    ctx = ExecutionContext(bytes(20),0,1,0,bytes(32),30_000_000,[],1,0,0)
    state = CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    child = Code()
    if writes:
        child.emit(("SSTORE", 44, 57))
        child.emit(0)
        child.emit(0)
        child.raw.append(0xa0)
    child.emit(("CODECOPY", 3, ("address", "reply"), len(reply)))
    child.emit(("REVERT" if bad else "RETURN", 3, len(reply)))
    child.label("reply", False)
    child.raw.extend(reply)
    state.set_code(TOKEN, child.image())
    state.set_storage(TOKEN, 44, 31)
    state.set_code(PAIR, runtime)
    args = PROBE + TOKEN.rjust(32,b"\0") + DST.rjust(32,b"\0") + word(AMOUNT)
    msg = Message(3_000_000, PAIR, OWNER, 0, args, runtime, is_static=static)
    parent = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, OWNER))
    call, = parent.children
    observation = (call.msg.sender, call.msg.to, call.msg.value, bytes(call.msg.data), call.msg.is_static,
                   call.is_error, call.output)
    return observation, parent.is_error, parent.output, state.get_storage(TOKEN,44), parent.get_log_entries()


def expected(reply, bad, static=False, writes=False):
    if static and writes:
        reply, bad = b"", True
    if len(reply) > 4096:
        error = b""
    elif bad:
        error = REASON
    elif not reply:
        error = None
    elif len(reply) < 32:
        error = b""
    elif not any(reply[:32]):
        error = REASON
    else:
        error = None
    committed = writes and error is None
    call = (PAIR, TOKEN, 0, TRANSFER+DST.rjust(32,b"\0")+word(AMOUNT), static, bad, reply)
    return call, error is not None, error or b"", 57 if committed else 31, ((TOKEN,(),b""),) if committed else ()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("book", "tenet", "source", "frontend-tools", "frontend"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    tool, book = args.tenet.resolve(), args.book.resolve()
    frozen = args.source.read_text()
    body = frozen[frozen.index("  action sendToken("):frozen.index("  action update(")]
    assert body in (TOOLS/"fixtures/checked-pair-transfer.tenet").read_text()
    sys.path.insert(0, str((args.frontend_tools / "pair").resolve()))
    original = runpy.run_path(str(args.frontend_tools/"pair/check-transfer.py"))
    with gzip.open(args.frontend_tools/"pair/uniswap-lp.json.gz") as f:
        corpus = json.load(f)
    pair = original["anchors"]["blob"](corpus,corpus["runtime"])
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        doc = path/"image.json"
        process(tool, ["lower-book",book,"-o",doc], True)
        image = json.loads(doc.read_text())
        c,r = (bytes.fromhex(image[k][2:]) for k in ("bytecode","deployedBytecode"))
        assert any("gas-forwarding policy" in x for x in image["manifest"]["assumptions"])
        for candidate in (r,alternative()):
            verify(tool,book,path,c if candidate == r else install(candidate),candidate,True)
            samples = (b"",b"bad",b"x"*31,word(0),word(1),word(2),word(2**256-1),
                       word(0)+b"x",word(2)+b"x",word(2)+bytes(4096-32),word(2)+bytes(4097-32))
            for payload in samples:
                for bad in (True,False):
                    if len(payload) < 256:
                        old, outcome = original["skim"](pair,payload,bad)
                        got = execute(candidate,payload,bad)
                        assert got[:3] == ((old.msg.sender,old.msg.to,old.msg.value,bytes(old.msg.data),
                                          old.msg.is_static,old.is_error,old.output),outcome.is_error,outcome.output)
                    for static in (True,False):
                        for writes in (True,False):
                            assert execute(candidate,payload,bad,static,writes) == expected(payload,bad,static,writes)
        for change,payload,bad in (("selector",word(2),False),("recipient",word(2),False),
                ("quantity",word(2),False),("target",word(2),False),("static",word(2),False),
                ("limit",word(2)+bytes(4096-32),False),("reason",b"a",True),
                ("bubble",b"a",True),("only-one",word(2),False)):
            altered = alternative(change)
            assert execute(altered,payload,bad) != expected(payload,bad),change
            verify(tool,book,path,install(altered),altered,False)
        # A well-typed private action demanding first_word == 1 has a distinct
        # result for noncanonical true words. The optional-nonzero policy must decline it.
        source = (TOOLS/"fixtures/checked-pair-transfer.tenet").read_text()
        baseline = "Abi.first_word(data) != 0"
        assert source.count(baseline) == 1
        changed = path/"altered.tenet"
        changed.write_text(source.replace(baseline, "Abi.first_word(data) == 1"))
        policy = path/"altered.bendtt"
        subprocess.run([args.frontend.resolve(),"prove","--verdict",changed,"-o",policy],
                       cwd=args.frontend_tools.resolve().parent, check=True)
        process(tool,["lower-book",policy,"-o",doc],False,"unsupported")
        declarations = book.read_text().split("\n\n")
        (i,) = [i for i,d in enumerate(declarations) if d.startswith("runtime_3a_byte__length : ")]
        source = declarations[i]
        length = source.split(" =\n",1)[0]
        zero = next(d.split(" =\n",1)[0].split(" : ",1)[0] for d in declarations if d.startswith("Word.zero : "))
        width = length.split(" -> (Word ",1)[1][:-1]
        declarations[i] = length + " =\n  λ_v0 => (" + zero + " " + width + ")"
        altered = path/"changed-length.bendtt"
        altered.write_text("\n\n".join(declarations))
        process(tool,["kernel",altered],True)
        process(tool,["lower-book",altered,"-o",doc],False,"unauthenticated")
    print("Two layouts each matched 88 Cancun calls, including child storage and log rollback; "
          "18 original Pair skim paths agreed per layout. Nine observable changes and an altered length primitive were refused.")


if __name__ == "__main__":
    main()
