#!/usr/bin/env python3
"""Run the Silk assembler's vault fixture on py-evm's independent Cancun VM."""

from pathlib import Path
import argparse
import os
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from vault_comparison import Comparison

ROOT = Path(__file__).resolve().parents[1]
ALICE = (0x1234).to_bytes(20, "big")
BOB = (0x5678).to_bytes(20, "big")
VAULT = (0xC0DE).to_bytes(20, "big")


def word(value):
    return value.to_bytes(32, "big")


def selector(signature):
    return keccak(signature.encode())[:4]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-model", action="store_true", help="check Cancun observations against the Bend ABI entry")
    compare = parser.parse_args().compare_model
    if compare and not os.environ.get("TENET_BEND"):
        parser.error("--compare-model needs TENET_BEND")
    with tempfile.TemporaryDirectory() as directory:
        generator = Path(directory) / "vault-image"
        subprocess.run(["silk", "build", "src/vault_image.silk", "-o", generator], cwd=ROOT, check=True)
        for label, inputs in [("assembler", []), ("source", [ROOT / "examples/vault/vault.tenet"])]:
            creation = subprocess.check_output([generator, *inputs])
            model = subprocess.check_output([generator, *inputs, "--model"]) if compare and inputs else None
            exercise(label, creation, compare, model)


def exercise(label, creation, compare, model):
    comparison = Comparison(model)
    context = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    calls = []
    slots = {who: int.from_bytes(keccak(who.rjust(32, b"\0") + word(1)), "big") for who in (ALICE, BOB)}
    def account():
        return (state.get_storage(VAULT, 0), {who: state.get_storage(VAULT, slot) for who, slot in slots.items()},
                state.get_balance(VAULT))

    class ObservedVM(state.computation_class):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if parent_computation is not None and message.sender == VAULT:
                calls.append((message.to, message.value, message.data_as_bytes, account()))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    vm = ObservedVM
    state.set_balance(ALICE, 40)
    state.set_balance(BOB, 10)
    tx = BaseTransactionContext(0, ALICE)
    created = vm.apply_create_message(state, Message(5_000_000, b"", ALICE, 0, b"", creation,
                                                     create_address=VAULT), tx)
    assert not created.is_error and created.output and state.get_code(VAULT) == created.output

    def call(who, data, value=0, static=False, record=True):
        msg = Message(2_000_000, VAULT, who, value, data, state.get_code(VAULT), is_static=static)
        before = account()
        calls.clear()
        result = vm.apply_message(state, msg, BaseTransactionContext(0, who))
        if compare and record:
            comparison.record(who, data, value, static, before, account(), result, calls)
        return result

    def owed(who):
        result = call(BOB, selector("owedTo(address)") + who.rjust(32, b"\0"), static=True, record=False)
        assert not result.is_error and len(result.output) == 32
        return int.from_bytes(result.output, "big")

    def snapshot():
        return (owed(ALICE), owed(BOB), state.get_storage(VAULT, 0),
                state.get_balance(VAULT), state.get_balance(ALICE), state.get_balance(BOB))

    def event(who, signature, amount):
        return (VAULT, (int.from_bytes(keccak(signature.encode()), "big"), int.from_bytes(who, "big")),
                word(amount))

    deposit = selector("deposit()")
    withdraw = selector("withdraw(uint256)")
    for who, value in ((ALICE, 20), (BOB, 3)):
        result = call(who, deposit, value)
        assert not result.is_error
        assert result.get_log_entries() == (event(who, "Deposited(address,uint256)", value),)
        slot = int.from_bytes(keccak(who.rjust(32, b"\0") + word(1)), "big")
        assert state.get_storage(VAULT, slot) == value
    assert snapshot() == (20, 3, 23, 23, 20, 7)

    queried = call(BOB, selector("owedTo(address)") + ALICE.rjust(32, b"\0"), static=True)
    assert not queried.is_error and queried.output == word(20)

    result = call(ALICE, withdraw + word(7))
    assert not result.is_error and len(result.children) == 1
    assert result.children[0].msg.to == ALICE and result.children[0].msg.value == 7
    assert result.get_log_entries() == (event(ALICE, "Withdrawn(address,uint256)", 7),)
    baseline = snapshot()
    assert baseline == (13, 3, 16, 16, 27, 7)

    result = call(ALICE, withdraw + word(14))
    assert result.is_error and result.output == selector("Insufficient(uint256,uint256)") + word(13) + word(14)
    assert snapshot() == baseline

    for invalid in (b"", deposit + b"\0", withdraw, b"\xff" * 4, selector("owedTo(address)") + word(1 << 160)):
        assert call(ALICE, invalid).is_error and snapshot() == baseline
    assert call(ALICE, withdraw + word(1), 1).is_error and snapshot() == baseline
    assert call(ALICE, deposit, static=True).is_error and snapshot() == baseline

    # A receiver can refuse payment. Both the debit and the log must roll back.
    state.set_code(ALICE, bytes.fromhex("5f5ffd"))
    refused = call(ALICE, withdraw + word(7))
    assert refused.is_error and len(refused.children) == 1 and refused.children[0].is_error
    assert not refused.get_log_entries() and snapshot() == baseline
    # Insufficient headroom for the aggregate, after the per-user write succeeded.
    state.set_storage(VAULT, 0, 2**256 - 1)
    before = snapshot()
    overflow = call(BOB, deposit, 1)
    assert overflow.is_error and overflow.output == selector("Panic(uint256)") + word(0x11)
    assert snapshot() == before
    if compare:
        comparison.verify(ROOT)
    print(f"Cancun vault {label} passed ({len(creation)} creation bytes, {len(created.output)} runtime bytes)")


if __name__ == "__main__":
    main()
