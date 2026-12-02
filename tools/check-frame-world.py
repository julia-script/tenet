#!/usr/bin/env python3
"""Compare native multi-account messages and post-state with py-evm Cancun."""
import json
from pathlib import Path
import subprocess
import tempfile

from eth._utils.address import generate_contract_address, generate_safe_contract_address
from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.exceptions import Revert
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.forks.cancun.transaction_context import CancunTransactionContext
from eth.vm.message import Message

ROOT = Path(__file__).resolve().parents[1]
TENET = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
SENDER, A, B, C, EMPTY = 0x999, 0x100, 0x200, 0x300, 0x400


def address(w):
    return w.to_bytes(20, "big")


def word(n):
    return "0x" + n.to_bytes(32, "big").hex()


def push(n):
    width = (n.bit_length() + 7) // 8
    return bytes([0x5f + width]) + n.to_bytes(width, "big")


def call(target, op=0xf1, value=0, out=0, input_size=0, gas=200_000):
    stack = push(out) + push(0) + push(input_size) + push(0)
    if op in (0xf1, 0xf2):
        stack += push(value)
    return stack + push(target) + push(gas) + bytes([op])


def save(key):
    return push(key) + b"\x55"


def account(code=b"", balance=0, nonce=0, storage=None):
    return {"code": "0x" + code.hex(), "balance": hex(balance), "nonce": hex(nonce),
            "storage": {hex(k): hex(v) for k, v in (storage or {}).items()}}


def expected(spec, extra_accounts=()):
    sender, to = (address(int(spec[f], 16)) for f in ("caller", "to"))
    coinbase = address(spec.get("coinbase", 0))
    history = [bytes.fromhex(x[2:]) for x in reversed(spec.get("blockHashes", []))]
    ctx = ExecutionContext(coinbase, spec.get("timestamp", 0), spec.get("number", 0), 0,
                           spec.get("prevRandao", 0).to_bytes(32, "big"), spec.get("gasLimit", 0),
                           history, spec.get("chainId", 0), spec.get("baseFee", 0), 0)
    state = CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    watched = {address(int(x, 16)) for x in spec["alloc"]} | {address(EMPTY)} | set(extra_accounts)
    for key, acct in spec["alloc"].items():
        addr = address(int(key, 16))
        state.set_code(addr, bytes.fromhex(acct["code"][2:]))
        state.set_nonce(addr, int(acct["nonce"], 16))
        state.set_balance(addr, int(acct["balance"], 16))
        for slot, value in acct["storage"].items():
            state.set_storage(addr, int(slot, 16), int(value, 16))
    state.persist()
    for entry in spec.get("accessList", []):
        addr = address(entry["address"])
        state.mark_address_warm(addr)
        for key in entry["storageKeys"]:
            state.mark_storage_warm(addr, key)
    for addr in (sender, to, coinbase):
        state.mark_address_warm(addr)
    msg = Message(spec["gas"], to, sender, spec["value"], bytes.fromhex(spec["data"][2:]), state.get_code(to),
                  is_static=spec.get("static", False))
    result = state.computation_class.apply_message(
        state, msg, CancunTransactionContext(spec.get("gasPrice", 0), sender,
                                              blob_versioned_hashes=[bytes.fromhex(x[2:]) for x in spec.get("blobHashes", [])]))
    deleted = set(result.get_accounts_for_deletion())
    for addr in deleted:
        state.delete_account(addr)
    accounts = {}
    for addr in watched:
        if addr in deleted:
            continue
        if hex(int.from_bytes(addr, "big")) not in spec["alloc"] and not state.account_exists(addr):
            continue
        storage, transient = {}, {}
        for key in range(16):
            value = state.get_storage(addr, key)
            if value:
                storage[word(key)] = word(value)
            raw = state.get_transient_storage(addr, key)
            if any(raw):
                transient[word(key)] = word(int.from_bytes(raw, "big"))
        accounts["0x" + addr.hex()] = {"balance": word(state.get_balance(addr)), "nonce": state.get_nonce(addr),
                                       "code": "0x" + state.get_code(addr).hex(), "storage": storage,
                                       "transientStorage": transient}
    return {
        "status": "revert" if isinstance(getattr(result, "_error", None), Revert) else "exception" if result.is_error else "success",
        "gasRemaining": result.get_gas_remaining(), "refundCounter": result.get_gas_refund(),
        "output": "0x" + result.output.hex(), "accounts": accounts,
        "logs": [{"address": "0x" + addr.hex(), "topics": [word(n) for n in topics], "data": "0x" + data.hex()}
                 for addr, topics, data in result.get_log_entries()],
    }


def constructor(runtime, prefix=b""):
    # Copy bytes appended after the constructor into memory and return them.
    size = push(len(runtime))
    body = size + b"\x61\x00\x00\x5f\x39" + size + b"\x5f\xf3"
    offset = (len(prefix) + len(body)).to_bytes(2, "big")
    return prefix + size + b"\x61" + offset + b"\x5f\x39" + size + b"\x5f\xf3" + runtime


def create_opcode(value, salt):
    return (b"" if salt is None else push(salt)) + b"\x36\x5f" + push(value) + bytes([0xf0 if salt is None else 0xf5])


def creation_cases(compare):
    copy = b"\x36\x5f\x5f\x37"
    revert = b"\x5f\x5f\xfd"
    returns = b"\x60\x3c\x5f\x52\x60\x20\x5f\xf3"
    runtime = b"\x30" + save(1) + b"\x33" + save(2) + b"\x60\x04\x5f\x55" + returns

    def execute(name, init, salt=None, value=2, nonce=1, suffix=b"", collision=None, gas=700_000,
                callback=False, static=False):
        child = (generate_contract_address(address(A), nonce) if salt is None
                 else generate_safe_contract_address(address(A), salt, init))
        target = int.from_bytes(child, "big")
        factory = copy + create_opcode(value, salt) + save(0)
        if callback:
            factory += call(target, value=1, out=32) + save(3)
        factory += suffix
        alloc = {hex(SENDER): account(balance=100), hex(A): account(factory, 50, nonce)}
        if collision is not None:
            alloc[hex(target)] = collision
        spec = {"caller": hex(SENDER), "to": hex(A), "data": "0x" + init.hex(), "value": 0,
                "gas": gas, "alloc": alloc, "static": static}
        return compare(name, spec, [child])

    for salt in (None, 0xdeadbeef):
        init = constructor(runtime, b"\x34" + save(4) + b"\x60\x0b\x5f\x5f\xa1")
        execute("deploy then call", init, salt=salt, callback=True)
        execute("prefunded creation address", init, salt=salt, collision=account(balance=12), callback=True)
        for nonce in (0, 127, 128, 256, 2**64 - 2, 2**64 - 1):
            execute("RLP nonce boundary", init, salt=salt, nonce=nonce)
        execute("insufficient endowment", init, salt=salt, value=51)
        execute("static factory", init, salt=salt, static=True)
        execute("collision with live code", init, salt=salt, collision=account(returns))
        execute("collision with account nonce", init, salt=salt, collision=account(nonce=1))
        execute("parent revert after creation", init, salt=salt, suffix=revert)
        suffix = b"\x3d\x5f\x5f\x3e\x3d\x5f\xf3"
        execute("constructor revert data", bytes.fromhex("60425f5260205ffd"), salt=salt, suffix=suffix)
        execute("invalid runtime prefix", constructor(b"\xef"), salt=salt, suffix=suffix)
        execute("max runtime", push(24576) + b"\x5f\xf3", salt=salt, gas=7_000_000)
        execute("runtime too large", push(24577) + b"\x5f\xf3", salt=salt, gas=7_000_000)
        execute("insufficient code deposit gas", push(1024) + b"\x5f\xf3", salt=salt, gas=80_000)
        execute("largest initcode", bytes(49152), salt=salt)
        execute("oversized initcode", bytes(49153), salt=salt)
        execute("empty initcode", b"", salt=salt)
        execute("constructor selfdestruction", push(EMPTY) + b"\xff", salt=salt)
        init = constructor(push(EMPTY) + b"\xff")
        child = (generate_contract_address(address(A), 1) if salt is None
                 else generate_safe_contract_address(address(A), salt, init))
        # The doomed account's code is still accessible until the outer frame commits.
        after_destruct = push(int.from_bytes(child, "big")) + b"\x3b" + save(5)
        if salt is not None:
            after_destruct += copy + create_opcode(0, salt) + save(6)
        execute("fresh selfdestruct then inspect and recreate", init, salt=salt, callback=True, suffix=after_destruct)
        execute("fresh self-beneficiary burns balance", constructor(b"\x30\xff"), salt=salt, callback=True)


def opcode_cases(compare):
    """Execute every valid byte on a populated stack, and every undefined byte."""
    from eth.vm.forks.cancun.computation import CancunComputation

    valid = set(CancunComputation.opcodes)
    seed = b"".join(push(i) for i in range(1, 18))
    finish = push(128) + b"\x52" + push(160) + push(0) + b"\xf3"
    header = dict(to=hex(A), caller=hex(SENDER), gas=1_000_000, value=3, data="0x123456")
    source = bytes.fromhex("602a5f5260205ff3")
    def check(name, code, created=()):
        state = {hex(A): account(code, 50, 1, {2: 11}), hex(B): account(source, 6, 1), hex(SENDER): account(balance=100)}
        return compare(name, dict(header, alloc=state), created)

    for op in range(256):
        name = f"Cancun opcode 0x{op:02x}"
        code = seed + bytes([op]) + finish
        created = ()
        if op not in valid:
            assert check(name, code)["status"] == "exception"
            continue
        if 0x60 <= op <= 0x7f:
            width = op - 0x5f
            code = seed + bytes([op]) + bytes(range(1,width+1)) + finish
        elif op in (0x56,0x57):
            prefix = seed + push(1)
            dest = len(prefix) + 4
            code = prefix + push(dest) + bytes([op,0xfe,0x5b]) + finish
        elif op in (0x37,0x39,0x5e):
            code = seed + push(32) + push(1) + push(8) + bytes([op]) + finish
        elif op == 0x3e:
            code = seed + call(B, out=32) + push(32) + push(0) + push(64) + bytes([op]) + finish
        elif op == 0x3c:
            code = seed + push(32) + push(0) + push(8) + push(B) + bytes([op]) + finish
        elif op in (0x55,0x5d):
            code = seed + push(37) + push(2) + bytes([op]) + finish
        elif op in (0x31,0x3b,0x3f,0xff):
            code = seed + push(B) + bytes([op]) + finish
        elif op in (0xf1,0xf2,0xf4,0xfa):
            code = seed + call(B, op=op, value=1, out=32) + finish
        elif op in (0xf0,0xf5):
            salt = 29 if op == 0xf5 else None
            code = seed + (push(salt) if salt is not None else b"") + push(0) + push(0) + push(0) + bytes([op]) + finish
            new = generate_contract_address(address(A),1) if salt is None else generate_safe_contract_address(address(A),salt,b"")
            created = (new,)
        result = check(name, code, created)
        assert result["status"] == ("revert" if op == 0xfd else "success"), name

    # Exercise arithmetic carry, signed minima, large shifts and zero divisors.
    # Include every stack result in the returned memory rather than sampling it.
    edges = [0, 1, 31, 32, 63, 64, 255, 256, 2**64-1, 2**128+1, 2**255, 2**256-1]
    for op in sorted(valid & (set(range(1,12)) | set(range(0x10,0x1e)))):
        code = b""
        pairs = [(a,b) for a in edges for b in edges]
        for i,(a,b) in enumerate(pairs):
            if op in (8,9):
                code += push(edges[(i+i//len(edges)) % len(edges)])
            code += push(b) + push(a) + bytes([op]) + push(32*i) + b"\x52"
            if op in (0x15,0x19):
                code += b"\x50"
        code += push(len(pairs)*32) + push(0) + b"\xf3"
        check(f"arithmetic edges 0x{op:02x}", code)

    history = [word(i + 1) for i in range(256)]
    reads = b"".join(push(n) + b"\x40" + push(32*pos) + b"\x52"
                     for pos,n in enumerate((4096-256,4096-257,4096,4097)))
    compare("BLOCKHASH inclusive 256-block boundary",
            dict(header, number=4096, blockHashes=history, value=0,
                 alloc={hex(A): account(reads + push(128) + push(0) + b"\xf3", nonce=1)}))

    read_value = bytes.fromhex("345f5260205ff3")
    via_delegate = call(C, op=0xf4, out=32) + bytes.fromhex("5060205ff3")
    outer = call(B, op=0xf2, value=7, out=32) + bytes.fromhex("5060205ff3")
    for body in (read_value, via_delegate, bytes.fromhex("60015f55")):
        state = {hex(A): account(outer, balance=50, nonce=1), hex(B): account(body, nonce=1), hex(C): account(read_value,nonce=1)}
        compare("value-bearing CALLCODE in a static frame", dict(header, static=True,value=0,alloc=state))
    print(f"Exercised all {len(valid)} Cancun opcodes and {256-len(valid)} undefined bytes.")


def main():
    write = push(19) + save(0) + push(99) + push(1) + b"\x5d" + push(0x123) + b"\x5f\x5f\xa1"
    # Read the child's calldata, account/storage address, sender, origin, value,
    # balance, own-account code size and size of the bytecode actually running.
    facts = b"\x5f\x35" + save(2)
    for slot, expr in enumerate([b"\x30", b"\x33", b"\x32", b"\x34", b"\x47", b"\x30\x3b", b"\x38"], 3):
        facts += expr + save(slot)
    ret = b"\x60\x42\x5f\x52\x60\x20\x5f\xf3"
    # A one-byte message calls B. Reentry with no data executes the suffix.
    body = call(B, value=7) + save(2) + b"\x00"
    reenter = b"\x36\x15" + push(5 + len(body)) + b"\x57" + body + b"\x5b\x60\x07\x5f\x55\x00"
    child = write + call(C, value=3) + b"\x50"
    callback = call(A, value=1) + b"\x50\x00"
    read_accounts = b""
    for slot, (addr, opcode) in enumerate([(B, 0x31), (B, 0x3b), (B, 0x3f), (C, 0x3f), (EMPTY, 0x3f)]):
        read_accounts += push(addr) + bytes([opcode]) + save(slot)
    read_accounts += push(17) + push(2) + push(0) + push(B) + b"\x3c" + push(17) + push(0) + b"\xf3"
    specs = [
        ("call", push(31) + b"\x5f\x52" + call(B, value=7, out=32, input_size=32) + save(1) + b"\x60\x20\x5f\xf3", write + facts + ret, b""),
        ("delegatecall", call(B, 0xf4) + save(1), facts + write, b""),
        ("callcode", call(B, 0xf2, value=3) + save(1), facts + write, b""),
        ("staticcall rejects storage", call(B, 0xfa, gas=40_000) + save(1), write, b""),
        ("staticcall returns", call(B, 0xfa, out=32) + save(1) + b"\x60\x20\x5f\xf3", ret, b""),
        ("cold slots are per owner", b"\x5f\x54\x50" + call(B) + b"\x50" + call(B) + b"\x50", b"\x5f\x54\x50", b""),
        ("nested callback", reenter, child, callback),
        ("nested revert", reenter, child + b"\x5f\x5f\xfd", callback),
        ("nested exception", reenter, child + b"\xfe", callback),
        ("root rollback", call(B, value=7) + b"\x50\x5f\x5f\xfd", write + call(C, value=2) + b"\x50", ret),
        ("original word across calls", call(B) + b"\x50" + call(B) + b"\x50", b"\x5f\x54\x15\x60\x09\x57\x5f\x5f\x55\x00\x5b\x60\x0b\x5f\x55", b""),
        ("extcode", read_accounts, ret, b""),
        ("existing-code beneficiary", call(B) + b"\x50", push(C) + b"\xff", ret),
        ("empty beneficiary", call(B) + b"\x50", push(EMPTY) + b"\xff", ret),
        ("new account value", call(EMPTY, value=3) + save(1) + call(EMPTY, value=4) + save(2), b"", b""),
    ]
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        filename = Path(tmp) / "frame.json"

        def compare(name, spec, extra_accounts=()):
            nonlocal count
            filename.write_text(json.dumps(spec))
            actual = json.loads(subprocess.check_output([TENET, "frame", "--world", filename]))
            reference = expected(spec, extra_accounts)
            assert actual == reference, (name, spec["gas"], actual, reference)
            count += 1
            return actual

        for name, a, b, c in specs:
            state = {hex(SENDER): account(balance=300), hex(A): account(a, 40, 1, {0: 7}),
                     hex(B): account(b, 13, 1, {0: 11}), hex(C): account(c, nonce=1)}
            spec = {"to": hex(A), "caller": hex(SENDER), "value": 5, "data": "0x01", "alloc": state, "gas": 500_000}
            full = compare(name, spec)
            cost = spec["gas"] - full["gasRemaining"]
            for amount in {0, 3000, max(0, cost - 1), cost}:
                compare(name, dict(spec, gas=amount))
        static = {"to": hex(A), "caller": hex(SENDER), "value": 0, "data": "0x", "gas": 300_000, "static": True}
        for code in (call(B, out=32) + bytes.fromhex("60205ff3"), b"\x60\x01\x5f\x55", call(B, value=1)):
            compare("static message", dict(static, alloc={hex(A): account(code, balance=2), hex(B): account(ret)}))
        for addr in (4, 2):
            spec = {"to": hex(addr), "caller": hex(SENDER), "value": 0, "data": "0xabcd", "alloc": {},
                    "gas": 100}
            compare("top-level precompile", spec)
            compare("top-level precompile OOG", dict(spec, gas=1))
        facts = dict(number=120, timestamp=123, gasLimit=4_000_000, coinbase=C, baseFee=40,
                     gasPrice=41, prevRandao=456, chainId=11, blockHashes=[word(42), word(89)],
                     blobHashes=[word(812)], accessList=[{"address": B, "storageKeys": [1]}])
        env_code = b"".join(bytes([op]) + save(i) for i, op in enumerate([0x32,0x3a,0x41,0x42,0x43,0x44,0x45,0x46,0x48,0x4a]))
        env_code += push(119) + b"\x40" + save(10) + push(118) + b"\x40" + save(11)
        env_code += push(0) + b"\x49" + save(12) + push(1) + b"\x49" + save(13)
        env_code += push(1) + b"\x54" + b"\x50" + push(C) + b"\x31\x50" + push(0) + b"\x31\x50"
        compare("nested block context and access-list warmth",
                dict(static, **facts, static=False, gas=900_000,
                     alloc={hex(A): account(call(B, gas=700_000)), hex(B): account(env_code)}))
        creation_cases(compare)
        opcode_cases(compare)
        for malformed in [dict(static, alloc={hex(A): {"nonce": -1}}),
                          dict(static, alloc={"0x01": {}, "0x1": {}}),
                          dict(static, alloc={hex(A): {"code": "0x1"}}),
                          dict(static, alloc={hex(A): {"storage": {"0x01": "0x0", "0x1": "0x2"}}}),
                          dict(static, alloc={hex(A): account()}, gas="0x10000000000000000"),
                          dict(static, alloc={hex(A): account()}, value=2)]:
            filename.write_text(json.dumps(malformed))
            invalid = subprocess.run([TENET, "frame", "--world", filename], capture_output=True)
            assert invalid.returncode and not invalid.stdout
    print(f"Matched py-evm on {count} multi-account Cancun messages.")


if __name__ == "__main__":
    main()
