#!/usr/bin/env python3
"""Compare constructor suffixes to solc 0.4.26 and 0.8.30 under each explicit ABI policy."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "check_runtime_routes.py"))
environment = runpy.run_path(str(HERE.parents[1] / "spike/s2/suites/weth/run.py"))["environment"]

SOURCE = """import Base
{}contract Seed:
  state:
    values: Map<Address,U256>
  init(who: Address, amount: U256):
    do Tx<Seed,Unit>:
      self.values[who] := amount
      return Unit{{}}
  view get(who: Address) -> U256: self.values[who]
"""


def compile_solidity(module, legacy):
    contents = ("contract Seed { mapping(address=>uint256) public values; "
                "constructor(address who, uint256 amount) " + ("public " if legacy else "")
                + "{ values[who] = amount; } }")
    outputs = {"*": {"*": ["evm.bytecode.object", "evm.deployedBytecode.object"]}}
    spec = dict(language="Solidity", sources={"Seed.sol": {"content": contents}},
                settings=dict(optimizer=dict(enabled=True, runs=200), outputSelection=outputs))
    script = ("const solc=require(process.argv[1]);"
              "if(!solc.version().startsWith(process.argv[2]))throw Error(solc.version());"
              "const input=require('fs').readFileSync(0,'utf8');"
              "process.stdout.write((solc.compileStandardWrapper || solc.compile)(input))")
    command = ["node", "-e", script, str(module.resolve()), "0.4.26+commit.4563c3fc" if legacy else "0.8.30+commit.73712a01"]
    data = json.loads(subprocess.run(command, input=json.dumps(spec), capture_output=True, text=True, check=True).stdout)
    evm = data["contracts"]["Seed.sol"]["Seed"]["evm"]
    return {"bytecode": "0x"+evm["bytecode"]["object"], "deployedBytecode": "0x"+evm["deployedBytecode"]["object"]}


def deploy(artifact, tail, value=0, slot=0):
    state = environment()
    sender, account = (0x123).to_bytes(20, "big"), (0x456).to_bytes(20, "big")
    state.set_balance(sender, 100)
    code = bytes.fromhex(artifact["bytecode"][2:]) + tail
    tx = BaseTransactionContext(0, sender)
    result = state.computation_class.apply_create_message(
        state, Message(6_000_000, b"", sender, value, b"", code, create_address=account), tx)
    if not result.is_error:
        assert state.get_code(account) == bytes.fromhex(artifact["deployedBytecode"][2:])
    else:
        assert not state.get_code(account) and result.output == b""
    return result.is_error, state.get_storage(account, slot), state.get_balance(account)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--legacy-solc", type=Path, required=True)
    parser.add_argument("--modern-solc", type=Path, required=True)
    args = parser.parse_args()
    policies = {"legacy": "@abi(static_words=calldataload, address=low160)\n", "modern": "@abi(solidity)\n", "exact": ""}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        tenet = {policy: helpers["build"](root / policy, SOURCE.format(attr), args.tenet.resolve())[0]
                 for policy, attr in policies.items()}
        references = {"legacy": compile_solidity(args.legacy_solc, True),
                      "modern": compile_solidity(args.modern_solc, False)}
        word = lambda n: n.to_bytes(32, "big")
        for who in (0xabcd, (1 << 211) + 0xabcd):
            words = word(who) + word((1 << 249) + 37)
            for length in (0, 1, 12, 31, 32, 33, 63, 64, 65, 96):
                tail = (words + bytes(32))[:length]
                addr = int.from_bytes(tail[:32].ljust(32, b"\0"), "big") % (1 << 160)
                amount = int.from_bytes(tail[32:64].ljust(32, b"\0"), "big")
                slot = int.from_bytes(keccak(word(addr)+word(0)), "big")
                for policy, image in tenet.items():
                    if policy != "exact":
                        assert deploy(image, tail, slot=slot) == deploy(references[policy], tail, slot=slot)
                    refused = policy != "legacy" and (length < 64 or who >= 1 << 160 or policy == "exact" and length != 64)
                    assert deploy(image, tail, slot=slot) == (refused, 0 if refused else amount, 0)
        for image in [*references.values(), *tenet.values()]:
            assert deploy(image, word(0xabcd)+word(17), 1) == (True, 0, 0)
    print("Matched constructor packing, dirty addresses, truncation, trailing input and payability across both Solidity ABIs; canonical Tenet remained exact.")


if __name__ == "__main__":
    main()
