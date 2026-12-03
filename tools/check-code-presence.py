"""Check EXTCODESIZE against the checked frame and actual mutable Cancun worlds."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
from unittest.mock import patch

from eth_hash.auto import keccak
from eth._utils.address import generate_contract_address
from eth.vm.forks.cancun.computation import CancunComputation


HERE = Path(__file__).resolve().parent
FRAME = runpy.run_path(str(HERE / "check-frame-world.py"))


def worlds(tenet, scratch):
    address, push, account = (FRAME[k] for k in ("address", "push", "account"))
    parent, factory, sender = FRAME["A"], FRAME["B"], FRAME["SENDER"]
    created = int.from_bytes(generate_contract_address(address(factory), 1), "big")
    init = FRAME["constructor"](b"\x00", prefix=b"\x30\x3b\x50")

    # Inspect the future address before and after a foreign factory invocation.
    # During its own constructor runtime code is still absent. The subcall can
    # commit the new account or roll creation back before returning to the caller.
    def get(target):
        return push(target) + b"\x3b\x15\x15"

    read_pair = (
        get(created)
        + push(0)
        + b"\x52"
        + FRAME["call"](factory, gas=600_000)
        + b"\x50"
        + get(created)
        + push(32)
        + b"\x52"
        + push(64)
        + push(0)
        + b"\xf3"
    )
    factory_create = (
        push(int.from_bytes(init, "big"))
        + push(0)
        + b"\x52"
        + push(len(init))
        + push(32 - len(init))
        + push(0)
        + b"\xf0\x50"
    )
    for name, code, child, target, bits, calls in [
        ("ordinary code", get(factory), b"\x00", factory, [True], []),
        ("empty EOA", get(sender), b"", sender, [False], []),
        ("precompile", get(4), b"", 4, [False], []),
        (
            "create committed",
            read_pair,
            factory_create + b"\x00",
            created,
            [False, False, True],
            [0xF1, 0xF0],
        ),
        (
            "factory reverted",
            read_pair,
            factory_create + b"\x5f\x5f\xfd",
            created,
            [False, False, False],
            [0xF1, 0xF0],
        ),
    ]:
        if len(bits) == 1:
            code += push(0) + b"\x52" + push(32) + push(0) + b"\xf3"
        spec = dict(
            to=hex(parent),
            caller=hex(sender),
            value=0,
            gas=900_000,
            data="0x",
            alloc={
                hex(parent): account(code, 7, 1),
                hex(factory): account(child, 0, 1),
                hex(sender): account(balance=10),
            },
        )
        inspected, frames = [], []
        opcodes = dict(CancunComputation.opcodes)
        for opcode in (0x3B, 0xF0, 0xF1):
            original = opcodes[opcode]

            def record(computation, opcode=opcode, original=original):
                if opcode == 0x3B:
                    address_value = computation._stack.values[-1]
                    addr = (
                        address(address_value)
                        if isinstance(address_value, int)
                        else address_value.rjust(20, b"\0")[-20:]
                    )
                    size = len(computation.state.get_code(addr))
                    inspected.append((int.from_bytes(addr, "big"), size != 0))
                    original(computation=computation)
                    assert computation._stack.values[-1] == size
                else:
                    frames.append(opcode)
                    original(computation=computation)

            opcodes[opcode] = record
        with patch.object(CancunComputation, "opcodes", opcodes):
            reference = FRAME["expected"](spec, [address(created)])
        assert inspected == [(target, x) for x in bits] and frames == calls, (name, inspected, frames)
        fixture = scratch / "world.json"
        fixture.write_text(json.dumps(spec))
        actual = json.loads(subprocess.check_output([tenet, "frame", "--world", fixture]))
        assert actual == reference and actual["status"] == "success", name
        results = [bits[0], bits[-1]] if calls else bits
        assert actual["output"] == "0x" + "".join(int(bit).to_bytes(32, "big").hex() for bit in results), name
        assert ("0x" + address(created).hex() in actual["accounts"]) == (name == "create committed")
    print(
        "Five full Cancun worlds matched py-evm, including CREATE commit, rollback and exact observation targets."
    )


def contract(tenet, scratch):
    helpers = runpy.run_path(str(HERE / "check-uniform-anchors.py"))
    fixture = (HERE / "fixtures/code-presence-contract.tenet").read_text()
    observer = (HERE / "fixtures/uniform-receipt.tenet").read_text()
    source, book = scratch / "observed.tenet", scratch / "observed.bendtt"
    source.write_text("import Tenet.Frame as F\nimport Tenet.Numbers as N\n" + fixture + "\n" + observer)
    subprocess.run([tenet, "prove", "--verdict", source, "-o", book], check=True)
    definitions = book.read_bytes()
    empty = hashlib.sha256(b"{}").hexdigest()
    corpus = {"states": {empty: {}}, "blobs": {}}

    def blob(raw):
        digest = hashlib.sha256(raw).hexdigest()
        corpus["blobs"][digest] = raw.hex()
        return digest

    target = "00" * 19 + "42"
    case = dict(
        before=empty,
        at_entry=empty,
        after=empty,
        kind="call",
        sender="00" * 19 + "11",
        address="00" * 19 + "22",
        status="success",
        logs=[],
        children=[],
        static=False,
        environment=dict(block=1, timestamp=0, chain=1),
        data=blob(keccak(b"check(address)")[:4] + bytes.fromhex(target).rjust(32, b"\0")),
    )

    def check(present, expected, address, valid):
        case["codeObservations"] = [dict(afterChildren=0, address=address, present=present)]
        case["output"] = blob(int(expected).to_bytes(32, "big"))
        pool = helpers["BytePool"]()
        claim = helpers["proposition"](corpus, 0, case, "Probe", 1, {}, {}, pool)
        book.write_bytes(definitions)
        with book.open("a") as out:
            pool.flush(out)
            out.write(claim)
        result = subprocess.run([tenet, "kernel", book], text=True, capture_output=True)
        if valid:
            assert result.returncode == 0, result.stderr
        else:
            assert result.returncode == 1 and "rejected Anchor0" in result.stderr, result.stderr

    check(True, True, target, True)
    check(False, False, target, True)
    check(False, True, target, False)
    check(True, True, "00" * 19 + "43", False)
    source.write_text(fixture.replace("to: Address", "to: U256"))
    invalid = subprocess.run([tenet, "prove", "--check-only", source], text=True, capture_output=True)
    assert invalid.returncode == 1 and "action.check" in invalid.stderr, invalid.stderr
    print(
        "Both kernels checked source ABI returns for both code-presence values; changed target, bit, and argument type rejected."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        worlds(args.tenet.resolve(), temp)
        contract(args.tenet.resolve(), temp)
        subprocess.run(
            [
                args.tenet.resolve(),
                "prove",
                "--verdict",
                HERE / "fixtures/code-presence.tenet",
                "-o",
                temp / "receipt.bendtt",
            ],
            check=True,
        )
