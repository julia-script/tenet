#!/usr/bin/env python3
"""Compare strict Solidity word heads and accepted tails with solc on Cancun."""
import argparse
import json
import os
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
VERIFY = runpy.run_path(str(TOOLS / "check-scalar-refinement.py"))["verify"]
SOLIDITY = """
pragma solidity 0.8.30;
contract Vault {
    uint256 private owed;
    mapping(address => uint256) private deposits;
    function amount() external view returns (uint256) { return owed; }
    function owedTo(address who) external view returns (uint256) { return deposits[who]; }
    function combined(address a, uint256 offset, address b) external view returns (uint256) {
        unchecked { return deposits[a] + offset + deposits[b]; }
    }
}
"""


def compile_reference(solc, name, source):
    request = {"language": "Solidity", "sources": {"Vault.sol": {"content": source}},
               "settings": {"evmVersion": "cancun",
                            "outputSelection": {"*": {"*": ["evm.deployedBytecode.object", "storageLayout"]}}}}
    with tempfile.TemporaryFile(mode="w+") as stream:
        subprocess.run([solc, "--standard-json"], input=json.dumps(request), text=True,
                       stdout=stream, check=True)
        stream.seek(0)
        output = stream.read()
    result = json.loads(output[output.index("{"):])
    contract = result["contracts"]["Vault.sol"][name]
    return bytes.fromhex(contract["evm"]["deployedBytecode"]["object"]), contract["storageLayout"]


def compile_checked(tool, directory, source):
    directory.mkdir()
    path = directory / "vault.tenet"
    book = directory / "project.bendtt"
    output = directory / "image.json"
    path.write_text(source)
    env = {**os.environ, "PATH": "/nonexistent", "TENET_BEND": "/nonexistent"}
    subprocess.run([tool, "prove", "--verdict", path, "-o", book], env=env, check=True)
    subprocess.run([tool, "lower-book", book, "-o", output], env=env, check=True)
    obj = json.loads(output.read_bytes())
    return book, *(bytes.fromhex(obj[k][2:]) for k in ("bytecode", "deployedBytecode"))


def cases():
    def selector(signature):
        return keccak(signature.encode())[:4]
    word = lambda x: x.to_bytes(32, "big")
    for signature, args, addresses in (("amount()", [], []), ("owedTo(address)", [7], [0]),
                                        ("combined(address,uint256,address)", [7, 11, 19], [0, 2])):
        head = selector(signature) + b"".join(map(word, args))
        for size in range(len(head)):
            yield head[:size], False
        for tail in (b"", b"\xa5", bytes(range(32)), bytes(65)):
            yield head + tail, True
            for index in addresses:
                dirty = bytearray(head)
                dirty[4 + 32 * index] = 1
                yield bytes(dirty) + tail, False
    yield bytes.fromhex("ffffffff01"), False


def compare(candidate, reference):
    account, sender = bytes.fromhex("67" * 20), bytes.fromhex("42" * 20)
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    state.set_storage(account, 0, 39)
    for key, value in ((7, 17), (19, 29)):
        slot = int.from_bytes(keccak(key.to_bytes(32, "big") + (1).to_bytes(32, "big")), "big")
        state.set_storage(account, slot, value)
    tx = BaseTransactionContext(0, sender)
    count = 0
    for calldata, success in cases():
        outcomes = []
        for code in (candidate, reference):
            msg = Message(400_000, account, sender, 0, calldata, code, is_static=True)
            result = state.computation_class.apply_message(state, msg, tx)
            outcomes.append((None if result.is_success else type(result.error).__name__,
                             result.output, result.get_log_entries()))
        assert outcomes[0] == outcomes[1] and (outcomes[0][0] is None) == success, (calldata.hex(), outcomes)
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--solc", type=Path, required=True)
    args = parser.parse_args()
    tool = args.tenet.resolve()
    source = (TOOLS / "fixtures/checked-address-queries.tenet").read_text()
    source += "\n  view amount() -> U256:\n    self.owed\n"
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        exact = compile_checked(tool, d / "exact", source)
        modern = compile_checked(tool, d / "solidity", source.replace("contract Vault:", "@abi(solidity)\ncontract Vault:"))
        count = compare(modern[2], compile_reference(args.solc.resolve(), "Vault", SOLIDITY)[0])
        for a, b in ((exact, modern), (modern, exact)):
            VERIFY(tool, a[0], d, *a[1:], True)
            VERIFY(tool, a[0], d, *b[1:], False)
    print(f"Matched solc 0.8.30 for {count} Cancun calls; both exchanged length policies failed refinement.")


if __name__ == "__main__":
    main()
