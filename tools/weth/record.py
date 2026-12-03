#!/usr/bin/env python3
"""Record public WETH9 outcomes from the pinned ds-weth Solidity deployment."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

CREATION = "a72e7eaf9c3852a806f8bba3b4fd0bc1a65784e5493ae35b43c953959970f40f"
SOURCE = "de4f6da300ebf283e84078a1fb0e0fce7918d613caef50a8d7f85cca3e654483"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ds-weth-artifact", required=True, type=Path)
    parser.add_argument("--anchor-tools", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, canonical
    raw = bytes.fromhex(json.loads(args.ds_weth_artifact.read_text())["bytecode"][2:])
    if hashlib.sha256(raw).hexdigest() != CREATION:
        raise ValueError("creation image differs from the pinned solc 0.4.26 ds-weth build")
    owner, spender, dst, token = [x.to_bytes(20, "big") for x in [0x100, 0x200, 0x300, 0x400]]
    ctx = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)

    def create(state):
        msg = Message(8_000_000, b"", owner, 0, b"", raw, create_address=token)
        out = state.computation_class.apply_create_message(state, msg, BaseTransactionContext(0, owner))
        assert not out.is_error
        return out.output

    runtime = create(CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH))
    corpus = Corpus("ds-weth9", {"bytecode": "0x"+raw.hex(), "deployedBytecode": "0x"+runtime.hex()})
    state = corpus.vm().get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    state.set_balance(owner, 10**18)
    assert create(state) == runtime
    labels = ["deployment"]

    def call(label, payload, caller=owner, value=0, static=False, success=True):
        msg = Message(4_000_000, token, caller, value, payload, state.get_code(token), is_static=static)
        out = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, caller))
        assert out.is_error != success, (label, out._error)
        labels.append(label)
        return out

    def abi(signature, *values):
        return keccak(signature.encode())[:4]+b"".join(
            value.rjust(32,b"\0") if isinstance(value, bytes) else value.to_bytes(32,"big") for value in values)

    for view in ["name()", "symbol()", "decimals()", "totalSupply()"]:
        call(view, abi(view), static=True)
    call("empty receive", b"", value=17)
    call("short fallback", b"\xff", value=11)
    call("unknown selector fallback", bytes.fromhex("deadbeef11"), value=7)
    call("deposit", abi("deposit()"), value=5)
    call("nonpayable value rejected", abi("balanceOf(address)",owner), value=1, success=False)
    call("credit getter", abi("balanceOf(address)",owner), static=True)
    call("approve finite allowance", abi("approve(address,uint256)",spender,6))
    call("delegated finite transfer", abi("transferFrom(address,address,uint256)",owner,dst,4), spender)
    call("remaining allowance", abi("allowance(address,address)",owner,spender), static=True)
    call("reject insufficient allowance", abi("transferFrom(address,address,uint256)",owner,dst,3), spender, success=False)
    call("approve unlimited allowance", abi("approve(address,uint256)",spender,2**256-1))
    call("delegated unlimited transfer", abi("transferFrom(address,address,uint256)",owner,dst,4), spender)
    call("unlimited allowance preserved", abi("allowance(address,address)",owner,spender), static=True)
    call("direct transfer", abi("transfer(address,uint256)",dst,3))
    call("self transfer", abi("transfer(address,uint256)",owner,1))
    call("invalid direct balance", abi("transfer(address,uint256)",dst,2**256-1), success=False)
    call("static approval rollback", abi("approve(address,uint256)",spender,1), static=True, success=False)
    call("zero withdraw from short words", abi("withdraw(uint256)"))
    call("positive withdraw", abi("withdraw(uint256)",5))
    state.set_code(owner, bytes.fromhex("63deadbeef6000526004601cfd"))
    refusal = call("recipient refuses value", abi("withdraw(uint256)",3), success=False)
    assert refusal.output == bytes.fromhex("deadbeef")
    state.set_code(owner, bytes.fromhex("600160005500"))
    call("recipient exceeds zero stipend", abi("withdraw(uint256)",0), success=False)
    state.set_code(owner, b"")
    call("too little wrapped credit", abi("withdraw(uint256)",2**256-1), success=False)
    call("static withdrawal", abi("withdraw(uint256)",1), static=True, success=False)
    # A forced transfer bypasses the contract's storage. Supply is the actual
    # account balance even if the wrapped-credit sum is smaller.
    state.set_balance(token,state.get_balance(token)+19)
    call("supply after external funding",abi("totalSupply()"),static=True)
    call("credit after external funding",abi("balanceOf(address)",owner),static=True)
    assert len(labels) == len(corpus.data["cases"])
    corpus.data.update(labels=labels, solc="0.4.26+commit.4563c3fc", tenet_source_sha256=SOURCE)
    with args.output.open("wb") as fp, gzip.GzipFile(filename="",fileobj=fp,mode="wb",mtime=0) as gz:
        gz.write(canonical(corpus.data)+b"\n")
    print(f"Recorded {len(labels)} independent WETH9 frames")


if __name__ == "__main__":
    main()
