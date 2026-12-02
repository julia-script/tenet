#!/usr/bin/env python3
"""Replay ethereum/tests v14.1 MCOPY recipient frames and check Cancun post-state roots."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import urllib.request

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ("https://raw.githubusercontent.com/ethereum/tests/9201075490807f58811078e9bb5ec895b4ac01a5/"
           "GeneralStateTests/Cancun/stEIP5656-MCOPY/MCOPY.json")
DIGEST = "2d09ea117da7084115a6389ff87e2085d1f355ed5f5f9780244536d81eb24c71"


def unhex(value):
    return bytes.fromhex(value.removeprefix("0x"))


def run_fixture(test, runner, directory):
    env = test["env"]
    tx = test["transaction"]
    target = unhex(tx["to"])
    code = directory / "code"
    account = test["pre"][tx["to"]]
    assert account["storage"] == {}
    code.write_bytes(unhex(account["code"]))
    calldata = directory / "calldata"
    context = ExecutionContext(unhex(env["currentCoinbase"]), int(env["currentTimestamp"], 16),
                               int(env["currentNumber"], 16), int(env["currentDifficulty"], 16),
                               unhex(env["currentRandom"]), int(env["currentGasLimit"], 16), [], 1,
                               int(env["currentBaseFee"], 16), int(env["currentExcessBlobGas"], 16))
    for post in test["post"]["Cancun"]:
        state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
        for address, info in test["pre"].items():
            owner = unhex(address)
            state.set_balance(owner, int(info["balance"], 16))
            state.set_nonce(owner, int(info["nonce"], 16))
            state.set_code(owner, unhex(info["code"]))
            assert not info["storage"]
        state.persist()
        signed = CancunVM.get_transaction_builder().decode(unhex(post["txbytes"]))
        data = unhex(tx["data"][post["indexes"]["data"]])
        assert data == signed.data and signed.to == target
        independent = state.apply_transaction(signed)
        assert not independent.is_error and not independent.get_log_entries()
        assert state.make_state_root() == unhex(post["hash"])

        # Keep py-evm's transaction-wide nonce, gas and fee accounting. Replace
        # the entire recipient storage with the result of the Silk frame.
        calldata.write_bytes(data)
        slots = subprocess.check_output([runner,"frame",code,calldata])
        assert len(slots) % 64 == 0
        state.delete_storage(target)
        for i in range(0, len(slots), 64):
            key = int.from_bytes(slots[i:i + 32], "big")
            value = int.from_bytes(slots[i + 32:i + 64], "big")
            state.set_storage(target, key, value)
        assert state.make_state_root() == unhex(post["hash"]), post["indexes"]
    print(f'{len(test["post"]["Cancun"])} published Cancun MCOPY post-state roots matched')


def check_transition(test, runner, directory, replayed):
    import rlp

    # The legacy transaction is already signed. Put its fields inside a block transaction list.
    env = dict(test["env"], withdrawals=[], parentBeaconBlockRoot="0x" + "00" * 32)
    block = dict(alloc=test["pre"], env=env)
    path = directory / "transition.json"
    sentinel = directory / "trace-keep.jsonl"
    sentinel.write_text("keep")

    def execute(*flags):
        path.write_text(json.dumps(block))
        return json.loads(subprocess.check_output([runner, "execute", *flags, path], cwd=directory))

    for post, oracle in zip(test["post"]["Cancun"], replayed, strict=True):
        signed = rlp.decode(unhex(post["txbytes"]))
        block["txs"] = "0x" + rlp.encode([signed]).hex()
        output = execute("--native")
        result = output["result"]
        assert result["stateRoot"] == post["hash"] and result["logsHash"] == post["logs"]
        assert int(result["gasUsed"], 16) == oracle["gasUsed"] and result["rejected"] == []
        assert output["body"] == block["txs"] and len(result["receipts"]) == 1
    print(f'{len(replayed)} released signed MCOPY transactions matched py-evm and EELS through native execution')
    # The same nonce cannot commit twice. Keep the first receipt and identify the rejected index.
    block["txs"] = "0x" + rlp.encode([signed, signed]).hex()
    repeated = execute()["result"]
    assert repeated["stateRoot"] == post["hash"] and repeated["receipts"] == result["receipts"]
    assert [r["index"] for r in repeated["rejected"]] == [1]
    assert sentinel.read_text() == "keep"
    path.write_text("{}")
    invalid = subprocess.run([runner, "execute", path], capture_output=True)
    assert invalid.returncode == 1 and not invalid.stdout and b"expected alloc" in invalid.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, help="local copy of the pinned MCOPY.json")
    args = parser.parse_args()
    if args.fixture:
        raw = args.fixture.read_bytes()
    else:
        with urllib.request.urlopen(FIXTURE, timeout=30) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise SystemExit("fixture digest does not match ethereum/tests v14.1")
    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        runner = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
        subprocess.run(["silk","build"], cwd=ROOT, check=True)
        run_fixture(json.loads(raw)["MCOPY"], runner, directory)
        fixture = directory / "MCOPY.json"
        fixture.write_bytes(raw)
        replayed = json.loads(subprocess.check_output([runner, "replay", fixture]))
        assert len(replayed) == 20 and all(r["passed"] and r["gasUsed"] > 0 for r in replayed)
        check_transition(json.loads(raw)["MCOPY"], runner, directory, replayed)
        bad = json.loads(raw)
        bad["MCOPY"]["post"]["Cancun"] = bad["MCOPY"]["post"]["Cancun"][:1]
        bad["MCOPY"]["post"]["Cancun"][0]["logs"] = "0x" + "ff" * 32
        fixture.write_text(json.dumps(bad))
        rejected = subprocess.run([runner, "replay", fixture], capture_output=True)
        assert rejected.returncode == 1 and json.loads(rejected.stdout)[0]["passed"] is False


if __name__ == "__main__":
    main()
