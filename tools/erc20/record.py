#!/usr/bin/env python3
"""Compile pinned OpenZeppelin ERC-20 and record independent Cancun call outcomes."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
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

REVISION = "c64a1edb67b6e3f4a15cca8909c9482ad33a02b0"
CREATION = "d4e4f6f6959e284e7482d27dd352b60661910a2c9db63e188be0edb39f28845c"
SOURCE = "2c59131716b4916ff3ed8cc724806ee30c80f79dca1006c9ff50d2787a6247d6"
MAX = 2**256 - 1


def artifact(solc, checkout, reference):
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip() == REVISION
    assert subprocess.check_output([solc, "--version"], text=True).startswith("0.8.30+commit.73712a01")
    inputs = {
        "language": "Solidity", "sources": {"Reference.sol": {"content": reference.read_text()}},
        "settings": {"evmVersion": "cancun", "optimizer": {"enabled": True, "runs": 200},
                     "outputSelection": {"Reference.sol": {"ReferenceToken":
                         ["storageLayout", "evm.bytecode.object", "evm.deployedBytecode.immutableReferences"]}}},
    }
    with tempfile.TemporaryFile(mode="w+") as output:
        subprocess.run([solc, "--base-path", ".", "--standard-json"], cwd=checkout,
                       input=json.dumps(inputs), text=True, stdout=output, check=True)
        output.seek(0)
        exported = output.read()
    result = json.loads(exported[exported.index("{"):])
    return result["contracts"]["Reference.sol"]["ReferenceToken"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("solc", "oz", "reference", "anchor-tools", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, canonical

    compiled = artifact(args.solc.resolve(), args.oz.resolve(), args.reference)
    creation = bytes.fromhex(compiled["evm"]["bytecode"]["object"])
    assert hashlib.sha256(creation).hexdigest() == CREATION
    layout = {field["label"]: int(field["slot"]) for field in compiled["storageLayout"]["storage"]}
    assert layout == {"_balances": 0, "_allowances": 1, "_totalSupply": 2, "_name": 3, "_symbol": 4}
    (ranges,) = compiled["evm"]["deployedBytecode"]["immutableReferences"].values()
    assert ranges and all(r["length"] == 32 for r in ranges)
    owner, spender, dst, token = [n.to_bytes(20, "big") for n in (0x100, 0x200, 0x300, 0x400)]
    ctx = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)

    def create(state):
        msg = Message(8_000_000, b"", owner, 0, b"", creation, create_address=token)
        output = state.computation_class.apply_create_message(state, msg, BaseTransactionContext(0, owner))
        assert not output.is_error
        return output.output

    runtime = create(CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH))
    assert all(int.from_bytes(runtime[r["start"]:r["start"]+32], "big") == int.from_bytes(owner,"big") for r in ranges)
    corpus = Corpus("OpenZeppelin ERC20", {"bytecode": "0x"+creation.hex(), "deployedBytecode": "0x"+runtime.hex()})
    state = corpus.vm().get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    for sender in (owner, spender, dst):
        state.set_balance(sender, 10**18)
    assert create(state) == runtime
    labels = ["constructor"]

    def call(label, signature="", values=(), sender=owner, value=0, static=False, succeeds=True, tail=b"", raw=None):
        args = b"".join(v.rjust(32, b"\0") if isinstance(v, bytes) else v.to_bytes(32, "big") for v in values)
        calldata = raw if raw is not None else keccak(signature.encode())[:4] + args + tail
        msg = Message(6_000_000, token, sender, value, calldata, runtime, is_static=static)
        result = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, sender))
        assert result.is_error != succeeds, (label, result._error)
        labels.append(label)
        return result.output

    for sig in ("name()", "symbol()", "decimals()", "owner()", "totalSupply()"):
        call(sig, sig, static=True)
    call("zero balance", "balanceOf(address)", (dst,), static=True)
    call("zero allowance", "allowance(address,address)", (owner, spender), static=True)
    call("unauthorized mint before receiver", "mint(address,uint256)", (0, 3), sender=dst, succeeds=False)
    call("unauthorized burn before sender", "burn(address,uint256)", (0, 3), sender=dst, succeeds=False)
    call("mint to zero", "mint(address,uint256)", (0, 4), succeeds=False)
    call("mint owner", "mint(address,uint256)", (owner, 100))
    call("transfer zero receiver before low balance", "transfer(address,uint256)", (0, 101), succeeds=False)
    call("insufficient balance", "transfer(address,uint256)", (dst, 101), succeeds=False)
    call("zero transfer emits", "transfer(address,uint256)", (dst, 0))
    call("trailing data transfer", "transfer(address,uint256)", (dst, 11), tail=b"\xaa\xbb\xcc")
    call("self transfer", "transfer(address,uint256)", (owner, 15))
    call("invalid spender", "approve(address,uint256)", (0, 10), succeeds=False)
    call("approve finite", "approve(address,uint256)", (spender, 20))
    call("finite allowance before bad receiver", "transferFrom(address,address,uint256)", (owner, 0, 21), sender=spender, succeeds=False)
    call("finite allowance rolls back on bad receiver", "transferFrom(address,address,uint256)", (owner, 0, 10), sender=spender, succeeds=False)
    call("finite transfer", "transferFrom(address,address,uint256)", (owner, dst, 7), sender=spender)
    call("remaining finite allowance", "allowance(address,address)", (owner, spender), static=True)
    call("approve infinite", "approve(address,uint256)", (spender, MAX))
    call("infinite transfer", "transferFrom(address,address,uint256)", (owner, dst, 8), sender=spender)
    call("remaining infinite allowance", "allowance(address,address)", (owner, spender), static=True)
    call("zero source finite zero spend", "transferFrom(address,address,uint256)", (0, dst, 0), sender=spender, succeeds=False)
    call("burn from zero", "burn(address,uint256)", (0, 0), succeeds=False)
    call("burn above balance", "burn(address,uint256)", (dst, 100), succeeds=False)
    call("owner burns", "burn(address,uint256)", (dst, 7))
    call("supply after burn", "totalSupply()", static=True)
    call("recipient after burn", "balanceOf(address)", (dst,), static=True)
    call("mint overflow", "mint(address,uint256)", (dst, MAX), succeeds=False)
    call("static approval", "approve(address,uint256)", (spender, 1), static=True, succeeds=False)
    call("static failing transfer before write", "transfer(address,uint256)", (dst, MAX), static=True, succeeds=False)
    call("static successful transfer protected", "transfer(address,uint256)", (dst, 1), static=True, succeeds=False)
    call("nonpayable before transfer", "transfer(address,uint256)", (0, 1), value=1, succeeds=False)
    call("dirty address", "balanceOf(address)", (2**160+5,), static=True, succeeds=False)
    call("truncated fixed input", raw=keccak(b"transfer(address,uint256)")[:4]+bytes(63), succeeds=False)
    call("unknown selector", raw=bytes.fromhex("decafbad"), succeeds=False)
    assert len(labels) == len(corpus.data["cases"])
    corpus.data.update(labels=labels, tenet_source_sha256=SOURCE, solidity_revision=REVISION,
                       projectedScalars={"0": {"bits": 160, "immutableOffsets": [r["start"] for r in ranges]},
                                         "1": {"bits": 256, "slot": layout["_totalSupply"]}})
    with args.output.open("wb") as fp, gzip.GzipFile(filename="", fileobj=fp, mode="wb", mtime=0) as gz:
        gz.write(canonical(corpus.data) + b"\n")
    print(f"Recorded {len(labels)} OpenZeppelin Cancun frames")


if __name__ == "__main__":
    main()
