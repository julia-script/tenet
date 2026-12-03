#!/usr/bin/env python3
"""Replay the pinned WETH9 withdrawal under its actual fixed recipient budget."""
import argparse
import gzip
import hashlib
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
from refinement_anchors import replay

TOOLS = Path(__file__).parent
call = runpy.run_path(str(TOOLS / "check-send-refinement.py"))
scalar, process, word, install, Code = (call[k] for k in ("scalar", "process", "word", "install", "Code"))
SELECTOR = keccak(b"withdraw(uint256)")[:4]


def concrete(code, data, expected_value, *, funds=41, status=True, size=2):
    who, weth = (0x1144).to_bytes(20,"big"), (0x1234).to_bytes(20,"big")
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    slot = int.from_bytes(keccak(who.rjust(32,b"\0")+word(0)), "big")
    state.set_balance(weth, funds)
    state.set_balance(who, 53)
    state.set_storage(weth, slot, 41)
    recipient = Code()
    recipient.emit(("MSTORE", 0, 0x9178))
    recipient.emit(("RETURN" if status else "REVERT", 30, size))
    state.set_code(who, recipient.image())
    result = state.computation_class.apply_message(state, Message(900_000, weth, who, 0, data, code),
                                                    BaseTransactionContext(0,who))
    entered = expected_value is not None and expected_value <= min(41,funds)
    if entered:
        (child,) = result.children
        assert child.msg.gas == 2300 and child.msg.value == expected_value
        assert child.msg.storage_address == child.msg.code_address == who and not child.msg.data_as_bytes
        assert child.is_error != status and child.output == (bytes.fromhex("9178") + bytes(size))[:size]
    else:
        assert not result.children
    good = entered and status and size <= 4096
    if good:
        assert not result.is_error and not result.output
        event = int.from_bytes(keccak(b"Withdrawal(address,uint256)"),"big")
        assert result.get_log_entries() == ((weth,(event,int.from_bytes(who,"big")),word(expected_value)),)
    else:
        assert result.is_error and type(result.error).__name__=="Revert"
        assert not result.get_log_entries()
        assert result.output == (result.children[0].output if entered and not status and size<=4096 else b"")
    paid = expected_value if good else 0
    assert state.get_storage(weth,slot)==41-paid
    assert state.get_balance(weth)==funds-paid and state.get_balance(who)==53+paid


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("tenet","book","full","reference","anchor-tools","weth-tools","frontend"):
        ap.add_argument("--"+k,type=Path,required=True)
    args=ap.parse_args()
    tool,book,full=args.tenet.resolve(),args.book.resolve(),args.full.resolve()
    sys.path.insert(0,str(args.anchor_tools.resolve()))
    sys.path.insert(0,str(args.weth_tools.resolve()))
    reference=args.reference.resolve()
    assert hashlib.sha256(reference.read_bytes()).hexdigest()=="20aed024252b59be6e6ece44ee2e9ceaefcd8c64f21985f90405fae775864d52"
    corpus=json.loads(gzip.decompress(reference.read_bytes()))
    def decl(p,n):
        return next(s for s in p.read_text().split("\n\n") if s.startswith(n+" : "))
    for n in ("action.withdraw","WrappedEther.arms","WrappedEther.read.balances","WrappedEther.write.balances"):
        assert decl(book,n)==decl(full,n)
    terms=runpy.run_path(str(args.weth_tools/"check-uniform-anchors.py"))
    paths=terms["mapping_paths"](corpus,{0:1,1:2},{0:3,1:4})
    direct=terms["mapping_paths"](corpus,{0:1,1:2},{0:0,1:1})
    reverse={logical:physical for physical,logical in direct.items()}
    selected=[r for r in corpus["cases"] if r["kind"]=="call" and corpus["blobs"][r["data"]].startswith(SELECTOR.hex())]
    assert len(selected)==6 and sum(len(r["children"]) for r in selected)==4
    (account,)={r["address"] for r in selected}
    def project(allocation):
        if account not in allocation or "storage" not in allocation[account]:
            return
        storage=allocation[account]["storage"]
        translated={}
        for k,v in storage.items():
            raw=int(k,16)
            if raw in paths:
                raw=reverse[paths[raw]]
            else:
                assert raw in (0,1,2), (raw,"unexplained reference storage")
            assert hex(raw) not in translated
            translated[hex(raw)]=v
        allocation[account]["storage"]=translated
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        out=d/"weth.json"
        process(tool,["lower-book",book,"-o",out],True)
        doc=json.loads(out.read_bytes())
        c,r=(bytes.fromhex(doc[k][2:]) for k in ("bytecode","deployedBytecode"))
        for creation,runtime in ((c,r),(install(r.replace(call["LIMIT"],call["ALTERNATE"])),r.replace(call["LIMIT"],call["ALTERNATE"]))):
            scalar["verify"](tool,book,d,creation,runtime,True)
            assert not replay("weth",corpus|{"cases":selected},creation,runtime,nested=True,fixed_gas=True,storage_projection=project)
            for tail,value in ((word(7),7),(b"",0),(b"\0",0),(bytes(31),0),(b"\1",1<<248),(word(6)+b"\xff",6)):
                concrete(runtime,SELECTOR+tail,value)
            concrete(runtime,SELECTOR[:3],None)
            concrete(runtime,SELECTOR+word(6),6,funds=3)
            for status in (True,False):
                for size in (0,17,4096,4097):
                    concrete(runtime,SELECTOR+word(9),9,status=status,size=size)
        (at,)=[pc for pc,op,imm in scalar["instructions"](r) if op==0x61 and imm==b"\x08\xfc"]
        for budget in (0,2299,2301):
            altered=r[:at+1]+budget.to_bytes(2,"big")+r[at+3:]
            try:
                concrete(altered,SELECTOR+word(0),0)
            except AssertionError:
                pass
            else:
                raise AssertionError("altered recipient budget was unobservable")
            scalar["verify"](tool,book,d,install(altered),altered,False)
        # A raw bad branch is traversed on a fresh neutral byte sequence.
        # Erasing the child reason remains a valid source proof but no longer
        # has the strict payment behavior represented by this projection.
        original = (TOOLS / "fixtures" / "checked-weth-withdraw.tenet").read_text()
        candidate = original.replace("Tx.revert(reason)", "Tx.revert(Bytes.empty())")
        assert candidate != original
        wrong = d / "different-failure.tenet"
        wrong.write_text(candidate)
        changed = d / "different-failure.bendtt"
        process(args.frontend.resolve(), ["prove","--verdict",wrong,"-o",changed],True)
        process(tool,["lower-book",changed,"-o",out],False,"unsupported entry or initializer")
        print("Two layouts matched six real WETH9 withdrawals with four exact 2300-gas handoffs, "
              "32 additional Cancun cases, and three altered stipend budgets.")


if __name__=="__main__":
    main()
