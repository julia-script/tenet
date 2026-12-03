#!/usr/bin/env python3
"""Exercise WETH9 legacy address decoding, receive and fallback in Cancun."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.vm.message import Message
from eth_hash.auto import keccak

helpers = runpy.run_path(str(Path(__file__).with_name("check_runtime_views.py")))
deploy = helpers["cancun"]["deploy_cancun"]
verify = helpers["verify"]


def selector(signature):
    return keccak(signature.encode())[:4]


def word(n):
    return n.to_bytes(32, "big")


def build(root, source, tool):
    root.mkdir()
    (root / "weth.tenet").write_text(source)
    (root / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./weth.tenet as W\n")
    proof = root / "PROOF.tenet"
    proof.write_text("import Base\nimport ./LAWS.tenet as L\n")
    book, output = root / "source.bendtt", root / "release.json"
    subprocess.run([tool, "build", "--release", proof, "-o", output], check=True)
    subprocess.run([tool, "prove", "--verdict", proof, "-o", book], check=True)
    artifact = json.loads(output.read_bytes())
    assert artifact["manifest"]["kernels"] == ["silk", "lean-bendtt"]
    return artifact, book


def reject_change(tool, book, root, artifact, old, new):
    runtime = bytes.fromhex(artifact["deployedBytecode"][2:])
    init = bytes.fromhex(artifact["bytecode"][2:])
    assert init.endswith(runtime) and runtime.count(old) == 1
    changed = runtime.replace(old, new)
    verify(tool, book, root, init[:-len(runtime)] + changed, changed, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    frozen = args.source.read_bytes()
    assert hashlib.sha256(frozen).hexdigest() == helpers["FROZEN"]
    original = frozen.decode()
    # Compile unmodified method bodies and only their referenced state field.
    routes = original[:original.index("  entry withdraw(")]
    routes = "\n".join(line for line in routes.splitlines() if not line.startswith((
        "    allowances:", "  view allowance("))) + "\n"
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        artifact, book = build(root / "routes", routes, tool)
        special = [item for item in artifact["abi"] if item["type"] in ("receive", "fallback")]
        assert special == [{"type": name, "stateMutability": "payable"} for name in ("receive", "fallback")]
        assert all(item.get("name") != "credit" for item in artifact["abi"])
        state, account, sender, tx, vm, code = deploy(artifact, reject_trailing=False)
        state.set_balance(sender, 10**8)

        def invoke(data, value=0, static=False):
            return vm.apply_message(state, Message(800_000, account, sender, value, data, code, is_static=static), tx)

        who = int.from_bytes(sender, "big")
        slot = int.from_bytes(keccak(word(who) + word(0)), "big")
        deposit = selector("deposit()")
        event = int.from_bytes(keccak(b"Deposit(address,uint256)"), "big")
        credit = 0
        for data in (b"", deposit[:1], deposit[:2], deposit[:3], b"\xff" * 4, b"unknown", deposit, deposit + b"\xa5"):
            for value in (0, 17):
                result = invoke(data, value)
                assert not result.is_error and result.output == b""
                assert result.get_log_entries() == ((account, (event, who), word(value)),)
                credit += value
                assert state.get_storage(account, slot) == credit
                assert state.get_balance(account) == credit
            assert invoke(data, 0, static=True).is_error
            assert state.get_storage(account, slot) == credit
        lookup = selector("balanceOf(address)")
        for arg in (word(who), word(who) + b"extra", word(who | (1 << 192)), b"", b"\xab", bytes(12) + sender[:7]):
            raw = int.from_bytes(arg[:32].ljust(32, b"\x00"), "big")
            key = raw & (2**160 - 1)
            expected = int.from_bytes(keccak(word(key)), "big")
            state.set_storage(account, int.from_bytes(keccak(word(key) + word(0)), "big"), expected)
            for static in (True, False):
                response = invoke(lookup + arg, static=static)
                assert not response.is_error and response.output == word(expected) and not response.get_log_entries()
            assert invoke(lookup + arg, 1).is_error

        # Taking fewer than 160 bits gives a different mapping leaf for a caller
        # outside the test accounts, and the all-input validator must reject it.
        mask = b"\x73" + b"\xff" * 20
        reject_change(tool, book, root, artifact, mask, mask[:-1] + b"\xfe")

        # The actual WETH arms both call credit(). Give the two routes distinct
        # state changes here to detect swapping their destinations.
        split = """import Base
contract WrappedEther:
  state:
    mark: U256
  payable receive():
    do Tx<WrappedEther,Unit>:
      self.mark := 11
  payable fallback(data: Bytes):
    do Tx<WrappedEther,Unit>:
      self.mark := 22
  view value() -> U256: self.mark
"""
        alt, alt_book = build(root / "distinct", split, tool)
        state, account, sender, tx, vm, code = deploy(alt)
        state.set_balance(sender, 50)
        for data, expected in ((b"", 11), (b"\0", 22), (b"\0\0\0", 22), (b"unknown", 22)):
            assert not invoke(data, 1).is_error and state.get_storage(account, 0) == expected
        # Invert the empty-calldata discriminator while preserving jump targets.
        reject_change(tool, alt_book, root, alt, b"\x36\x15", b"\x36\x19")
    print("Checked frozen deposit routes, legacy address words, and distinct receive/fallback dispatch in Cancun; rejected two image mutations.")


if __name__ == "__main__":
    main()
