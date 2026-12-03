#!/usr/bin/env python3
"""Compare checked address-slot reads and writes with solc, including nonzero padding."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parent
compile_reference = runpy.run_path(str(TOOLS / "check-solidity-calldata.py"))["compile_reference"]
SOLIDITY = """
pragma solidity 0.8.30;
contract Roles {
    address private owner;
    address private prior;
    function current() external view returns (address) {return owner;}
    function previous() external view returns (address) {return prior;}
    function replace(address next) external {prior=owner; owner=next;}
}
"""


def receipts(code):
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    account, sender = bytes.fromhex("a6"*20), bytes.fromhex("51"*20)
    ctx = BaseTransactionContext(0, sender)
    actions = []
    for pad in (0, 1, 2**96-1):
        other = (2**96-1) ^ pad
        state.set_storage(account, 0, (pad<<160) | 0xabc)
        state.set_storage(account, 1, (other<<160) | 0xdef)
        for value in (0, 0xabc, 2**160-1, 2**160):
            for method, tail, static in (
                ("replace(address)", value.to_bytes(32, "big"), True),
                ("replace(address)", value.to_bytes(32, "big"), False),
                ("current()", b"", True), ("previous()", b"", True),
            ):
                data = keccak(method.encode())[:4] + tail
                result = state.computation_class.apply_message(state, Message(
                    500_000, account, sender, 0, data, code, is_static=static), ctx)
                words = tuple(state.get_storage(account, i) for i in (0, 1))
                assert tuple(n>>160 for n in words) == (pad, other)
                actions.append((type(result.error).__name__ if result.is_error else "success",
                                result.output, result.get_log_entries(), words))
    return actions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--solc", required=True, type=Path)
    args = parser.parse_args()
    tool = args.tenet.resolve()
    reference, layout = compile_reference(args.solc.resolve(), "Roles", SOLIDITY)
    expected = receipts(reference)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "roles.tenet").write_bytes((TOOLS / "fixtures/checked-address-state.tenet").read_bytes())
        (root / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./roles.tenet as R\n")
        (root / "PROOF.tenet").write_text("import Base\nimport ./LAWS.tenet as L\n")
        verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
        env = {"HOME": directory, "PATH": "/nonexistent", "TENET_BENDTT": verifier}
        subprocess.run([tool, "build", "--release", "-o", "roles.json"], cwd=root, env=env, check=True)
        image = json.loads((root / "roles.json").read_bytes())
        assert image["storageLayout"]["types"] == layout["types"]
        assert image["storageLayout"]["storage"] == [
            {k: row[k] for k in ("slot", "offset", "type", "label")} for row in layout["storage"]]
        assert receipts(bytes.fromhex(image["deployedBytecode"][2:])) == expected
    print(f"Matched solc on {len(expected)} receipts and every physical address-slot padding bit.")


if __name__ == "__main__":
    main()
