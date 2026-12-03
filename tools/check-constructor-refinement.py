#!/usr/bin/env python3
"""Compare checked creation with frozen Cancun frames and a Solidity factory deploying the image."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile

from eth._utils.address import generate_contract_address
from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from refinement_anchors import read, replay

TOOLS = Path(__file__).resolve().parent
scalar = runpy.run_path(str(TOOLS / "check-scalar-refinement.py"))
process = runpy.run_path(str(TOOLS / "check-register-refinement.py"))["process"]
from lowering import Code, require


def word(x):
    return x.to_bytes(32, "big")


def install(init, runtime):
    init.emit(("CODECOPY", 27, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 27, len(runtime)))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("args", False)
    return init.image()


def independently_assemble(runtime, boot=False):
    init = Code()
    require(init, ("EQ", "CODESIZE", ("ADD", ("address", "args"), 64)))
    init.emit(("CODECOPY", 11, ("address", "args"), 64))
    if boot:
        init.jump("bad", ("SHR", 160, ("MLOAD", 11)))
        init.emit(("SSTORE", 0, "CALLVALUE"))
        init.emit(("SSTORE", 1, ("MLOAD", 43)))
        init.emit(("MSTORE", 96, 0))  # Fresh account's pre-write storage.
        init.emit(("MSTORE", 128, "CALLVALUE"))
        digest = int.from_bytes(keccak(b"Started(address,address,uint256,uint256)"), "big")
        for topic in (("MLOAD", 11), "CALLER", digest):
            init.emit(topic)
        init.emit(64)
        init.emit(96)
        init.raw.append(0xa3)
    else:
        # The source writes second twice before any observable handoff.
        init.emit(("SSTORE", 1, ("MLOAD", 43)))
        init.emit(("SSTORE", 0, ("MLOAD", 11)))
        init.emit(("SSTORE", 3, 2**256 - 1))
        init.emit(("SSTORE", 2, "CALLVALUE"))
    return install(init, runtime)


def factory_cases(images, compiler):
    compile_contract = runpy.run_path(str(TOOLS / "check-cli.py"))["check_solc_layout"]
    os.environ["TENET_SOLC"] = str(compiler)
    factory = compile_contract({"contractName": "Creator"}, """
        function spawn(bytes memory init) public payable returns (address child) {
            assembly {
                child := create(callvalue(), add(init,32), mload(init))
                if iszero(child) { revert(0,0) }
            }
        }
    """, bytecode=True)
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    sender = (0xbeef).to_bytes(20, "big")
    creator = (0xcafe).to_bytes(20, "big")
    state.set_balance(sender, 1_000_000)
    tx = BaseTransactionContext(0, sender)
    factory_code = bytes.fromhex(factory["deployedBytecode"][2:])
    state.set_code(creator, factory_code)
    owner = 2**159 + 29
    for creation, runtime in images:
        cases = [(word(owner) + word(19), True, 17), (word(0) + word(41), True, 0),
                 (word(2**160) + word(91), False, 13), (word(owner), False, 13),
                 (word(owner) + word(19) + b"\0", False, 13)]
        for args, valid, payment in cases:
            nonce = state.get_nonce(creator)
            address = generate_contract_address(creator, nonce)
            initial = state.get_balance(sender)
            payload = creation + args
            calldata = keccak(b"spawn(bytes)")[:4] + word(32) + word(len(payload)) + payload + bytes(-len(payload) % 32)
            result = state.computation_class.apply_message(
                state, Message(2_000_000, creator, sender, payment, calldata, factory_code), tx)
            assert len(result.children) == 1
            child = result.children[0]
            if valid:
                assert not result.is_error and not child.is_error
                assert result.output == address.rjust(32, b"\0") and state.get_code(address) == runtime
                assert state.get_balance(address) == state.get_storage(address, 0) == payment
                assert state.get_storage(address, 1) == int.from_bytes(args[32:], "big")
                signature = int.from_bytes(keccak(b"Started(address,address,uint256,uint256)"), "big")
                topics = (signature, int.from_bytes(creator, "big"), int.from_bytes(args[:32], "big"))
                assert result.get_log_entries() == ((address, topics, word(0) + word(payment)),)
                assert state.get_balance(sender) == initial - payment and state.get_nonce(creator) == nonce + 1
            else:
                assert type(result.error).__name__ == type(child.error).__name__ == "Revert"
                assert result.output == child.output == b"" and result.get_log_entries() == ()
                assert not state.get_code(address) and state.get_storage(address, 0) == state.get_balance(address) == 0
                assert state.get_balance(sender) == initial and state.get_nonce(creator) == nonce


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("tenet", "book", "event-book", "anchors", "solc"):
        ap.add_argument("--" + arg, required=True, type=Path)
    args = ap.parse_args()
    anchors = args.anchors.resolve()
    sys.path.insert(0, str(anchors.parents[1]))
    tool = args.tenet.resolve()
    cohorts = [read("constructor", directory / "constructor.json.gz")
               for directory in (anchors, anchors / "generated")]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)

        def pair(book, boot):
            json_file = d / "image.json"
            process(tool, ["lower-book", book, "-o", json_file], True)
            data = json.loads(json_file.read_bytes())
            c, r = (bytes.fromhex(data[k][2:]) for k in ("bytecode", "deployedBytecode"))
            other = independently_assemble(r, boot)
            assert other != c
            for image in (c, other):
                scalar["verify"](tool, book, d, image, r, True)
            return ((c, r), (other, r))

        observed = {}
        book = args.book.resolve()
        for init, runtime in pair(book, False):
            for cohort in cohorts:
                assert not replay("constructor", cohort, init, runtime)
            for pc, op, _ in scalar["instructions"](init[:-len(runtime)]):
                if op not in (0x34, 0x38, 0x39, 0x55):
                    continue
                replacement = {0x34: 0x36, 0x38: 0x36, 0x39: 0x37, 0x55: 0x5d}[op]
                changed = init[:pc] + bytes([replacement]) + init[pc+1:]
                if any(replay("constructor", f, changed, runtime) for f in cohorts):
                    scalar["verify"](tool, book, d, changed, runtime, False)
                    observed[op] = observed.get(op, 0) + 1
        assert set(observed) == {0x34, 0x38, 0x39, 0x55}, observed
        factory_cases(pair(args.event_book.resolve(), True), args.solc.resolve())
        print(f"Two creation layouts each matched {sum(len(f['cases']) for f in cohorts)} frozen roots; "
              f"{sum(observed.values())} observed init mutations rejected. Ten factory deployments matched.")


if __name__ == "__main__":
    main()
