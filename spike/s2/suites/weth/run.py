"""Run every upstream WETH9 Solidity test in a fresh Cancun state."""
import argparse
import json
from pathlib import Path

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak


def selector(signature):
    return keccak(signature.encode())[:4]


def environment():
    context = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    return CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)


def deploy(state, sender, account, contract, tx):
    code = bytes.fromhex(contract["bytecode"].removeprefix("0x"))
    msg = Message(15_000_000, b"", sender, 0, b"", code, create_address=account)
    if state.computation_class.apply_create_message(state, msg, tx).is_error or not state.get_code(account):
        raise AssertionError("deployment failed")


def run_suite(artifact, harness):
    sender, token, tests = [i.to_bytes(20, "big") for i in (0x100, 0x200, 0x300)]
    tests_to_run = [f["name"] for f in harness["abi"] if f.get("type") == "function" and f["name"].startswith("test")]
    if len(tests_to_run) != 12:
        raise AssertionError(f"expected 12 upstream tests, found {tests_to_run}")
    for name in sorted(tests_to_run):
        state = environment()
        vm = state.computation_class
        tx = BaseTransactionContext(0, sender)
        deploy(state, sender, token, artifact, tx)
        deploy(state, sender, tests, harness, tx)
        state.set_balance(tests, 10**20)

        def call(signature, args=b""):
            msg = Message(15_000_000, tests, sender, 0, selector(signature) + args, state.get_code(tests))
            return vm.apply_message(state, msg, tx)

        if call("setUp(address)", token.rjust(32,b"\0")).is_error:
            raise AssertionError(f"{name}: setUp failed")
        ran = call(name + "()")
        failed = call("failed()")
        if failed.is_error or len(failed.output) != 32:
            raise AssertionError(f"{name}: failed() getter failed")
        # DSTest.fail() sets a flag. A testFail must hit a revert or the flag.
        if (ran.is_error or int.from_bytes(failed.output, "big") != 0) != name.startswith("testFail"):
            raise AssertionError(f"{name}: unexpected DSTest result")
        print(name)
    print(f"{len(tests_to_run)} original WETH9 tests passed")


def run_stretches(artifact):
    state = environment()
    sender, token, donor = [i.to_bytes(20, "big") for i in (0x100, 0x200, 0x300)]
    tx = BaseTransactionContext(0, sender)
    state.set_balance(sender, 100)
    deploy(state, sender, token, artifact, tx)

    def call(to, data, value=0):
        msg = Message(2_000_000, to, sender, value, data, state.get_code(to))
        return state.computation_class.apply_message(state, msg, tx)

    def word(n):
        return n.to_bytes(32, "big")

    def read(sig, args=b""):
        result = call(token, selector(sig) + args)
        assert not result.is_error
        return int.from_bytes(result.output, "big")

    who = sender.rjust(32, b"\0")
    deposited = call(token, bytes.fromhex("deadbeef"), 23)
    assert not deposited.is_error and read("balanceOf(address)", who) == 23
    assert deposited.get_log_entries() == ((token, (int.from_bytes(keccak(b"Deposit(address,uint256)"),"big"),
                                                    int.from_bytes(sender,"big")), word(23)),)
    # solc 0.4.26 loads fixed ABI words with CALLDATALOAD and masks addresses.
    assert read("balanceOf(address)", b"\xff"*12 + sender) == 23
    assert read("balanceOf(address)") == 0
    assert not call(token, selector("withdraw(uint256)")).is_error
    assert not call(token, selector("withdraw(uint256)") + word(0) + b"\xa5").is_error
    assert read("balanceOf(address)", who) == 23
    # A balance transfer by SELFDESTRUCT invokes no receiver.
    state.set_balance(donor, 7)
    state.set_code(donor, b"\x73" + token + b"\xff")
    assert not call(donor, b"").is_error
    assert read("totalSupply()") == 30 and read("balanceOf(address)", who) == 23
    state.set_code(sender, bytes.fromhex("63deadbeef5f526004601cfd"))
    refused = call(token, selector("withdraw(uint256)") + word(5))
    assert refused.is_error and refused.output == bytes.fromhex("deadbeef") and not refused.get_log_entries()
    assert len(refused.children) == 1 and refused.children[0].msg.gas == 2300
    assert read("totalSupply()") == 30 and read("balanceOf(address)", who) == 23
    # A recipient whose receive body writes storage exceeds the legacy stipend.
    state.set_code(sender, bytes.fromhex("60015f5500"))
    too_costly = call(token, selector("withdraw(uint256)") + word(5))
    assert too_costly.is_error and too_costly.output == b"" and too_costly.children[0].is_error
    assert too_costly.children[0].msg.gas == 2300 and state.get_storage(sender,0) == 0
    assert read("totalSupply()") == 30 and read("balanceOf(address)", who) == 23
    state.set_code(sender, b"")
    paid = call(token, selector("withdraw(uint256)") + word(5))
    assert not paid.is_error and read("totalSupply()") == 25 and read("balanceOf(address)", who) == 18
    assert paid.get_log_entries() == ((token, (int.from_bytes(keccak(b"Withdrawal(address,uint256)"),"big"),
                                               int.from_bytes(sender,"big")), word(5)),)
    print("Fallback, forced ETH, stipend, revert data and withdrawal logs passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("artifact", type=Path)
    p.add_argument("harness", type=Path)
    opts = p.parse_args()
    artifact = json.loads(opts.artifact.read_text())
    run_suite(artifact, json.loads(opts.harness.read_text()))
    run_stretches(artifact)
