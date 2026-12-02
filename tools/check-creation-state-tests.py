#!/usr/bin/env python3
"""Replay published Cancun CREATE/CREATE2 size-limit post-state roots through native frames."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import urllib.request

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth_hash.auto import keccak
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
import rlp

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
BASE = ("https://raw.githubusercontent.com/ethereum/tests/9201075490807f58811078e9bb5ec895b4ac01a5/"
        "GeneralStateTests/Shanghai/stEIP3860-limitmeterinitcode/")
FIXTURES = {"createInitCodeSizeLimit": "c33c2a6d194110fb2b4c422831b6c5ae01bbee8c8b5cdafcd837ff68860761e7",
            "create2InitCodeSizeLimit": "c18715f048e851068f992f42b5618b9dd50d08c641a849e94a8b8f825143ee56"}


def raw(s):
    return bytes.fromhex(s.removeprefix("0x"))


def check(test, post, path):
    tx, env, alloc = test["transaction"], test["env"], deepcopy(test["pre"])
    sender = tx["sender"]
    limit = int(tx["gasLimit"][post["indexes"]["gas"]], 16)
    price = int(tx["gasPrice"], 16)
    data = tx["data"][post["indexes"]["data"]]
    value = int(tx["value"][post["indexes"]["value"]], 16)
    # Only the legacy envelope and trie encoding are reconstructed here. Every
    # EVM state update including the two nested contract creations comes from Tenet.
    intrinsic = 21_000 + sum(16 if x else 4 for x in raw(data))
    alloc[sender]["balance"] = hex(int(alloc[sender]["balance"], 16) - limit * price)
    alloc[sender]["nonce"] = hex(int(alloc[sender]["nonce"], 16) + 1)
    frame = {"to": tx["to"], "caller": sender, "gas": limit - intrinsic, "alloc": alloc,
             "value": value, "data": data, "chainId": 1, "number": env["currentNumber"],
             "timestamp": env["currentTimestamp"]}
    path.write_text(json.dumps(frame))
    result = json.loads(subprocess.check_output([RUNNER, "frame", "--world", path]))
    used = limit - result["gasRemaining"]
    billed = used - min(result["refundCounter"], used // 5)
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(bytes(20), 0, 0, 0, bytes(32), 0, [], 1, 0, 0),
                                     BLANK_ROOT_HASH)
    for key, account in result["accounts"].items():
        addr = raw(key)
        state.set_balance(addr, int(account["balance"], 16))
        state.set_nonce(addr, account["nonce"])
        state.set_code(addr, raw(account["code"]))
        for k, v in account["storage"].items():
            state.set_storage(addr, int(k, 16), int(v, 16))
    state.delta_balance(raw(sender), (limit - billed) * price)
    tip = billed * (price - int(env["currentBaseFee"], 16))
    if tip:
        state.delta_balance(raw(env["currentCoinbase"]), tip)
    assert state.make_state_root() == raw(post["hash"])
    logs = [[raw(x["address"]), [raw(topic) for topic in x["topics"]], raw(x["data"])] for x in result["logs"]]
    assert keccak(rlp.encode(logs)) == raw(post["logs"])

    # Run the published signed bytes through the real fee/nonce/receipt path.
    block_env = dict(env, withdrawals=[], parentBeaconBlockRoot="0x" + "00" * 32)
    body = "0x" + rlp.encode([rlp.decode(raw(post["txbytes"]))]).hex()
    path.write_text(json.dumps(dict(alloc=test["pre"], env=block_env, txs=body)))
    signed = json.loads(subprocess.check_output([RUNNER, "execute", "--native", path]))
    assert signed["result"]["stateRoot"] == post["hash"] and signed["result"]["logsHash"] == post["logs"]
    assert not signed["result"]["rejected"] and int(signed["result"]["gasUsed"], 16) == billed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-dir", type=Path)
    args = parser.parse_args()
    count = 0
    with tempfile.TemporaryDirectory() as temp:
        for name, sha in FIXTURES.items():
            filename = name + ".json"
            if args.fixture_dir:
                body = (args.fixture_dir / filename).read_bytes()
            else:
                with urllib.request.urlopen(BASE + filename, timeout=30) as response:
                    body = response.read()
            assert hashlib.sha256(body).hexdigest() == sha
            for test in json.loads(body).values():
                for post in test["post"]["Cancun"]:
                    check(test, post, Path(temp) / filename)
                    count += 1
    print(f"Matched {count} published Cancun CREATE/CREATE2 post-state and log roots.")


if __name__ == "__main__":
    main()
