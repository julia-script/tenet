"""Run the independently lowered sample terms as actual Cancun creation and runtime code."""
import json
from pathlib import Path

from generate import compile_term
from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak
from eth_abi import encode
from lowering import Code, constructor, strict_call, sum_bytes, vault


def word(x):
    return x.to_bytes(32, "big")


def account(x):
    return x.to_bytes(20, "big")


def call_data(name, types=(), args=()):
    return keccak(name.encode())[:4] + encode(types, args)


def world():
    ctx = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    return CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)


def constructor_checks():
    init, runtime = constructor()
    target, sender = account(11), account(42)
    state = world()
    state.set_balance(sender, 20)
    state.set_balance(target, 4)
    vm = state.computation_class
    ctx = BaseTransactionContext(0, sender)
    def deploy(args):
        msg = Message(1_000_000, b"", sender, 5, b"", init + args, create_address=target)
        return vm.apply_create_message(state, msg, ctx)
    for malformed in (word(3), word(3) + word(7) + b"\0"):
        got = deploy(malformed)
        assert got.is_error and got.output == b"" and state.get_balance(target) == 4
    result = deploy(word(3) + word(7))
    assert not result.is_error and result.output == runtime and state.get_code(target) == runtime
    assert state.get_balance(target) == 9
    assert [state.get_storage(target, s) for s in range(4)] == [3, 7, 5, 2**256 - 1]
    view = Message(100_000, target, sender, 0, call_data("read()"), runtime, is_static=True)
    assert vm.apply_message(state, view, ctx).output == word(3)


def bytes_checks():
    target, sender = account(11), account(42)
    code = sum_bytes()
    state = world()
    state.set_balance(sender, 1)
    ctx = BaseTransactionContext(0, sender)
    def run(data, value=0):
        msg = Message(2_000_000, target, sender, value, data, code)
        return state.computation_class.apply_message(state, msg, ctx)
    for v in (b"", bytes([4, 255]), bytes([255] * 4)):
        x = run(call_data("sum(bytes)", ["bytes"], [v]))
        assert not x.is_error and x.output == word(sum(v))
    good = call_data("sum(bytes)", ["bytes"], [b"\x01"])
    for bad in (call_data("sum(bytes)", ["bytes"], [bytes(5)]), good[:-1], good[:-1] + b"\x01",
                good + b"\0", good[:4] + word(0) + good[36:], bytes(4) + good[4:]):
        x = run(bad)
        assert x.is_error and x.output == b""
    assert run(good, 1).is_error


def vault_checks():
    state = world()
    lender, recipient = account(11), account(42)
    token_slot = int.from_bytes(keccak(word(42) + word(1)), "big")
    withdraw = call_data("withdraw(uint256)", ["uint256"], [1])
    runtime = vault()
    state.set_code(lender, runtime)
    ctx = BaseTransactionContext(0, recipient)
    handoffs = []

    class Observe(state.computation_class):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to == recipient:
                handoffs.append((state.get_storage(lender, 0), state.get_storage(lender, token_slot),
                                 state.get_balance(lender)))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    def run(payload, funds, credit, total, recipient_code=b"", static=False):
        handoffs.clear()
        state.set_balance(lender, funds)
        state.set_balance(recipient, 0)
        state.set_storage(lender, 0, total)
        state.set_storage(lender, token_slot, credit)
        state.set_storage(recipient, 0, 0)
        state.set_code(recipient, recipient_code)
        msg = Message(2_000_000, lender, recipient, 0, payload, runtime, is_static=static)
        return Observe.apply_message(state, msg, ctx)

    callback = Code()
    callback.jump("done", ("SLOAD", 0))
    callback.emit(("SSTORE", 0, 1))
    callback.emit(("MSTORE", 0, int.from_bytes(withdraw[:4], "big") << 224))
    callback.emit(("MSTORE", 4, 1))
    strict_call(callback, 11, 0, 0, 36)
    callback.label("done")
    callback.emit("STOP")
    callback.reject()
    result = run(withdraw, 2, 2, 2, callback.image())
    assert not result.is_error and result.output == b""
    assert handoffs == [(1, 1, 1), (0, 0, 0)]
    child = result.children[0]
    assert len(child.children) == 1 and child.children[0].msg.data_as_bytes == withdraw
    assert child.children[0].children[0].msg.value == child.msg.value == 1
    assert state.get_balance(lender) == 0 and state.get_balance(recipient) == 2
    assert state.get_storage(lender, 0) == state.get_storage(lender, token_slot) == 0
    event = (lender, (int.from_bytes(keccak(b"Withdrawn(address,uint256)"), "big"), 42), word(1))
    assert result.get_log_entries() == (event, event)
    bad = run(withdraw, 2, 0, 2)
    assert bad.is_error and bad.output == call_data("Insufficient(uint256,uint256)", ["uint256"]*2, [0, 1])
    underflow = run(withdraw, 2, 1, 0)
    assert underflow.is_error and underflow.output == bytes.fromhex("4e487b71") + word(0x11)
    assert run(withdraw[:-1], 2, 2, 2).is_error
    assert run(b"\xff"*4 + word(1), 2, 2, 2).is_error
    assert run(withdraw, 2, 2, 2, static=True).is_error
    for size in (4096, 4097):
        for reject in (False, True):
            code = Code()
            code.emit(("REVERT" if reject else "RETURN", 0, size))
            x = run(withdraw, 2, 2, 2, code.image())
            assert x.is_error == (reject or size > 4096)
            assert x.children[0].is_error == reject
            assert x.output == (bytes(size) if reject and size == 4096 else b"")
            assert state.get_storage(lender, 0) == (2 if x.is_error else 1)
            assert state.get_storage(lender, token_slot) == (2 if x.is_error else 1)


def generated_writes():
    for terms in ("writes.json", "holdout.json"):
        for name, writes in json.loads((Path(__file__).parent / terms).read_text()).items():
            _, code = compile_term(name, writes)
            state = world()
            sender, target = account(41), account(42)
            state.set_balance(sender, 100)
            ctx = BaseTransactionContext(0, sender)
            for value in (1, 17):
                result = state.computation_class.apply_message(
                    state, Message(500_000, target, sender, value, b"", code), ctx)
                assert not result.is_error and result.output == b""
                expected = {write["slot"]: value if write["value"] == "payment" else write["value"]
                            for write in writes}
                assert all(state.get_storage(target,k) == v for k,v in expected.items())


if __name__ == "__main__":
    generated_writes()
    constructor_checks()
    bytes_checks()
    vault_checks()
    print("S1 Cancun checks passed for creation, reentrant withdraw, and bounded sum(bytes)")
