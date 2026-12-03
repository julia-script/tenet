"""Record Uniswap v2 Pair's LP operations after a real initial mint in Cancun."""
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

CREATION = "c884817b0b634ee7a9c3daf1017f64b00f5574df06ee1ff27ca6f8fe7726e1d5"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("artifact", "anchor-tools", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, canonical

    artifact = json.loads(args.artifact.read_bytes())
    creation = bytes.fromhex(artifact["bytecode"].removeprefix("0x"))
    assert hashlib.sha256(creation).hexdigest() == CREATION
    pair, factory, asset0, asset1, owner, spender, dst = (
        value.to_bytes(20, "big") for value in range(0xbeef, 0xbef6)
    )
    ctx = ExecutionContext(bytes(20), 12345678, 33, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    runtime = bytes.fromhex(artifact["evm"]["deployedBytecode"]["object"])
    corpus = Corpus("Uniswap v2-core v1.0.1 Pair LP", {
        "bytecode": "0x" + creation.hex(), "deployedBytecode": "0x" + runtime.hex()
    })
    state = corpus.vm().get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    init = Message(8_000_000, b"", factory, 0, b"", creation, create_address=pair)
    result = state.computation_class.apply_create_message(state, init, BaseTransactionContext(0, factory))
    assert not result.is_error and result.output == runtime

    # The real Pair queries feeTo() and the two token balances during its mint.
    for address, balance in [(factory, 0), (asset0, 200_000), (asset1, 50_000)]:
        state.set_code(address, b"\x62" + balance.to_bytes(3, "big") + bytes.fromhex("5f5260205ff3"))
    labels = []

    def invoke(label, signature, *values, who=owner, static=False, success=True):
        payload = keccak(signature.encode())[:4]
        for value in values:
            payload += value.rjust(32, b"\0") if isinstance(value, bytes) else value.to_bytes(32, "big")
        message = Message(3_000_000, pair, who, 0, payload, runtime, is_static=static)
        result = state.computation_class.apply_message(state, message, BaseTransactionContext(0, who))
        assert result.is_error != success, (label, result._error)
        labels.append(label)

    invoke("setup initialize", "initialize(address,address)", asset0, asset1, who=factory)
    invoke("setup mint", "mint(address)", owner)
    assert state.get_storage(pair, 0) == 100_000
    corpus.data["cases"].clear()
    labels.clear()

    for view in ("name", "symbol", "decimals", "totalSupply", "factory", "token0", "token1",
                 "MINIMUM_LIQUIDITY", "getReserves", "price0CumulativeLast", "price1CumulativeLast", "kLast"):
        invoke(view, f"{view}()", static=True)
    invoke("initial shares", "balanceOf(address)", owner, static=True)
    invoke("transfer", "transfer(address,uint256)", dst, 7)
    invoke("self transfer", "transfer(address,uint256)", owner, 5)
    invoke("too many shares", "transfer(address,uint256)", dst, 100_001, success=False)
    invoke("approve", "approve(address,uint256)", spender, 12)
    invoke("allowance", "allowance(address,address)", owner, spender, static=True)
    invoke("delegated", "transferFrom(address,address,uint256)", owner, dst, 5, who=spender)
    invoke("excess approval", "transferFrom(address,address,uint256)", owner, dst, 8, who=spender, success=False)
    invoke("infinite approval", "approve(address,uint256)", spender, 2**256 - 1)
    invoke("infinite transfer", "transferFrom(address,address,uint256)", owner, dst, 6, who=spender)
    invoke("infinite retained", "allowance(address,address)", owner, spender, static=True)
    invoke("static transfer", "transfer(address,uint256)", dst, 0, static=True, success=False)
    assert len(labels) == len(corpus.data["cases"])
    specs = {str(field): {"bits": bits, "slot": slot} for field, slot, bits in (
        (0, 0, 256), (3, 5, 160), (4, 6, 160), (5, 7, 160), (9, 9, 256), (10, 10, 256),
        (11, 11, 256), (12, 12, 256)
    )}
    for field, offset, bits in ((6, 0, 112), (7, 112, 112), (8, 224, 32)):
        specs[str(field)] = {"slot": 8, "offset": offset, "bits": bits}
    corpus.data.update(labels=labels, projectedScalars=specs,
                       domainSeparator=hex(state.get_storage(pair, 3)),
                       solidity_revision="4dd59067c76dea4a0e8e4bfdda41877a6b16dedc")
    with args.output.open("wb") as fp, gzip.GzipFile(filename="", mode="wb", fileobj=fp, mtime=0) as gz:
        gz.write(canonical(corpus.data))
    print(f"Recorded {len(labels)} post-mint Uniswap Pair LP frames")


if __name__ == "__main__":
    main()
