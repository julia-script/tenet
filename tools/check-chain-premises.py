#!/usr/bin/env python3
"""Execute the Cancun side of the M1 theorem-premise witnesses."""
from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth_keys import keys

KEY = keys.PrivateKey(bytes.fromhex("11" * 32))
SENDER = KEY.public_key.to_canonical_address()
ACCOUNT = (0x1234).to_bytes(20, "big")
FOREIGN = (0x5678).to_bytes(20, "big")


def fresh_state():
    ctx = ExecutionContext(bytes(20), 1, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    state.set_balance(SENDER, 10**15)
    return state


def transact(state, to, data):
    unsigned = CancunVM.get_transaction_builder().create_unsigned_transaction(
        nonce=state.get_nonce(SENDER), gas_price=1, gas=500_000, to=to, value=0, data=data)
    result = state.apply_transaction(unsigned.as_signed_transaction(KEY, chain_id=1))
    assert not result.is_error, result.error if result.is_error else ""
    return result


def static_read(target, input_size):
    # Return buffer and input buffer both start at zero.
    return bytes.fromhex("60205f60") + bytes([input_size]) + bytes.fromhex("5f73") + target + bytes.fromhex("5afa50")


def transient_boundary():
    state = fresh_state()
    # Nonempty calldata writes both storage classes. Both branches return
    # TLOAD(0) and SLOAD(0), so the observations come from the contract.
    write = bytes.fromhex("60015f5d602a5f55")
    read = bytes.fromhex("5b5f5c5f525f5460205260405ff3")
    state.set_code(ACCOUNT, bytes.fromhex("361560") + bytes([5 + len(write)]) + b"\x57" + write + read)
    first = transact(state, ACCOUNT, b"set")
    second = transact(state, ACCOUNT, b"")
    assert first.output == (1).to_bytes(32, "big") + (42).to_bytes(32, "big")
    assert second.output == bytes(32) + (42).to_bytes(32, "big")
    print("Two signed transactions observed (transient, persistent) = (1, 42), then (0, 42)")


def query_callback():
    state = fresh_state()
    # The ordinary entry asks FOREIGN. FOREIGN invokes ACCOUNT's read-only
    # getter with a one-byte payload. Both static frames return storage[0].
    forward = static_read(FOREIGN, 0) + bytes.fromhex("60205ff3")
    getter = bytes.fromhex("5b5f545f5260205ff3")
    state.set_code(ACCOUNT, bytes.fromhex("3660") + bytes([4 + len(forward)]) + b"\x57" + forward + getter)
    state.set_code(FOREIGN, static_read(ACCOUNT, 1) + bytes.fromhex("60205ff3"))
    state.set_storage(ACCOUNT, 0, 42)
    outer = transact(state, ACCOUNT, b"")
    foreign, = outer.children
    nested, = foreign.children
    assert foreign.msg.is_static and nested.msg.is_static
    assert nested.msg.code_address == ACCOUNT and nested.msg.sender == FOREIGN
    assert not nested.is_error and not foreign.is_error
    assert outer.output == foreign.output == nested.output == (42).to_bytes(32, "big")
    print("Read-only nested frame observed storage[0] during the outer query")


def constructor_query():
    state = fresh_state()
    state.set_code(FOREIGN, bytes.fromhex("60015f5260205ff3"))
    # Install a one-byte STOP runtime after persisting the query's result.
    init = static_read(FOREIGN, 0) + bytes.fromhex("5f515f5560015ff3")
    creation = transact(state, b"", init)
    child, = creation.children
    account = creation.msg.storage_address
    assert child.msg.is_static and not child.is_error and child.output == (1).to_bytes(32, "big")
    assert state.get_storage(account, 0) == 1 and state.get_code(account) == b"\0"
    print("Signed CREATE observed a static reply and installed code with storage[0] = 1")


if __name__ == "__main__":
    transient_boundary()
    query_callback()
    constructor_query()
