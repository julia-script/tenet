#!/usr/bin/env python3
"""Compare full event-time accounts even when a later guard reverts the receipt."""
import argparse
import json
from pathlib import Path
import runpy
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).parent
calls = runpy.run_path(str(TOOLS / "check-send-refinement.py"))
scalar, process, word, install, Code = (calls[k] for k in ("scalar","process","word","install","Code"))
from lowering import require

SELECTOR = keccak(b"mark(uint256,uint256)")[:4]
EVENT = int.from_bytes(keccak(b"Marked(uint256)"),"big")
ERROR = keccak(b"Above(uint256,uint256)")[:4]


def alternative(change=None):
    code = Code()
    require(code,("EQ",("SHR",224,("CALLDATALOAD",0)),int.from_bytes(SELECTOR,"big")))
    require(code,("EQ","CALLDATASIZE",68))
    code.jump("bad","CALLVALUE")
    amount, limit = ("CALLDATALOAD",4), ("CALLDATALOAD",36)
    if change == "skip-reverted-event":
        code.jump("error",("GT",amount,limit))
    if change != "write-late":
        code.emit(("SSTORE",0,amount))
    if change == "temporary-transient":
        code.emit(17)
        code.raw.append(0x5c)
        code.emit(128)
        code.emit("MSTORE")
        code.emit(55)
        code.emit(17)
        code.raw.append(0x5d)
    code.emit(("MSTORE",5,amount))
    code.emit(EVENT)
    code.emit(32)
    code.emit(5)
    code.raw.append(0xa1)
    if change == "temporary-transient":
        code.emit(("MLOAD",128))
        code.emit(17)
        code.raw.append(0x5d)
    if change == "write-late":
        code.emit(("SSTORE",0,amount))
    code.jump("error",("GT",amount,limit))
    code.emit(("SSTORE",0,limit))
    code.emit("STOP")
    code.label("error")
    if change == "extra-reverted-event":
        code.emit(0)
        code.emit(0)
        code.raw.append(0xa0)
    code.emit(("MSTORE",0,int.from_bytes(ERROR,"big")))
    code.emit(("MSTORE",32,amount))
    code.emit(("MSTORE",64,limit))
    code.emit(("REVERT",28,68))
    code.reject()
    return code.image()


def observed(runtime, amount, limit, static=False):
    address, sender = (0xfc01).to_bytes(20,"big"), (0x42).to_bytes(20,"big")
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    state.set_storage(address,0,23)
    state.set_transient_storage(address,17,word(9))
    emitted = []
    class Traced(state.computation_class):
        def add_log_entry(self, account, topics, data):
            emitted.append((account,topics,data,state.get_storage(account,0),
                            int.from_bytes(state.get_transient_storage(account,17),"big"),
                            state.get_balance(account)))
            return super().add_log_entry(account,topics,data)
    msg = Message(950_000,address,sender,0,SELECTOR+word(amount)+word(limit),runtime,is_static=static)
    result = Traced.apply_message(state,msg,BaseTransactionContext(0,sender))
    status = type(result.error).__name__ if result.is_error else "success"
    receipt = (status,result.output,result.get_log_entries(),state.get_storage(address,0),
               int.from_bytes(state.get_transient_storage(address,17),"big"))
    return receipt,emitted


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tenet",type=Path,required=True)
    p.add_argument("--book",type=Path,required=True)
    args = p.parse_args()
    tool,book = args.tenet.resolve(),args.book.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        out = path/"image.json"
        process(tool,["lower-book",book,"-o",out],True)
        d = json.loads(out.read_bytes())
        creation,runtime = (bytes.fromhex(d[k][2:]) for k in ("bytecode","deployedBytecode"))
        correct = alternative()
        assert correct != runtime
        for c,r in ((creation,runtime),(install(correct),correct)):
            scalar["verify"](tool,book,path,c,r,True)
            for amount,limit in ((8,14),(14,8)):
                receipt,events = observed(r,amount,limit)
                assert len(events)==1 and events[0][1:]==((EVENT,),word(amount),amount,9,0)
                if amount<=limit:
                    assert receipt[0]=="success" and len(receipt[2])==1 and receipt[3]==limit
                else:
                    assert receipt==("Revert",ERROR+word(amount)+word(limit),(),23,9)
                assert observed(r,amount,limit,True)==(("WriteProtection",b"",(),23,9),[])
        for change in ("write-late","temporary-transient","skip-reverted-event","extra-reverted-event"):
            raw=alternative(change)
            expected,events=observed(correct,14,8)
            receipt,changed=observed(raw,14,8)
            assert receipt==expected and changed!=events,change
            scalar["verify"](tool,book,path,install(raw),raw,False)
        print("Both layouts agree on ordinary and static event-time accounts and later rollback. "
              "Four changed event prefixes preserved the receipt and failed validation.")


if __name__=="__main__":
    main()
