#!/usr/bin/env python3
"""Compare complete t8n results for signed transactions against unmodified Cancun EELS."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from eth.vm.forks.cancun import CancunVM
from eth.vm.forks.cancun.constants import BEACON_ROOTS_ADDRESS, BEACON_ROOTS_CONTRACT_CODE, HISTORY_BUFFER_LENGTH
from eth._utils.address import generate_contract_address
from eth_keys import keys
import rlp

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
BUILDER = CancunVM.get_transaction_builder()
KEY = keys.PrivateKey(bytes.fromhex("42" * 32))
SENDER = KEY.public_key.to_canonical_address()
TARGET = bytes.fromhex("11" * 20)
MINER = bytes.fromhex("22" * 20)
EMPTY = bytes.fromhex("33" * 20)


def hx(value):
    return "0x" + value.hex()


def tx(kind, nonce, *, gas=140_000, to=TARGET, value=9, data=b"", price=17, priority=6, access=(), key=KEY, chain=1, hashes=None, blob_fee=2):
    fields = dict(gas=gas, nonce=nonce, to=to, value=value, data=data)
    if kind == 0:
        unsigned = BUILDER.create_unsigned_transaction(**fields, gas_price=price)
        return rlp.decode(unsigned.as_signed_transaction(key, chain).encode())
    if kind == 1:
        unsigned = BUILDER.new_unsigned_access_list_transaction(**fields, gas_price=price, chain_id=chain, access_list=access)
    elif kind == 2:
        unsigned = BUILDER.new_unsigned_dynamic_fee_transaction(**fields, max_priority_fee_per_gas=priority,
                         max_fee_per_gas=price, chain_id=chain, access_list=access)
    else:
        unsigned = BUILDER.new_unsigned_blob_transaction(**fields, max_priority_fee_per_gas=priority,
                         max_fee_per_gas=price, chain_id=chain, access_list=access, max_fee_per_blob_gas=blob_fee,
                         blob_versioned_hashes=hashes if hashes is not None else [bytes([1]) + bytes(31)])
    return unsigned.as_signed_transaction(key).encode()


def main():
    python = os.environ.get("TENET_PYTHON", "python3")
    env = dict(currentCoinbase=hx(MINER), currentGasLimit=hex(4_000_000), currentBaseFee="0xa",
               currentNumber="0x3", currentTimestamp="0x44", currentRandom=hx(bytes(range(32))),
               currentExcessBlobGas="0x0", parentBeaconBlockRoot=hx(bytes(32)), withdrawals=[],
               blockHashes={"0x2": hx(bytes(range(32)))})
    count = 0
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        def compare(txs, *, code="", storage=None, alloc=None, native=True, missing_history=False):
            nonlocal count
            balances = {hx(SENDER): {"balance": hex(10**18)}, hx(TARGET): {"code": "0x" + code, "nonce": "0x1",
                        "storage": storage or {}}, hx(MINER): {"balance": "0x1"}}
            balances.update(alloc or {})
            block = dict(alloc=balances, env=env, txs=hx(rlp.encode(txs)))
            path = tmp / "block.json"
            path.write_text(json.dumps(block))
            cmd = [RUNNER, "execute", *(["--native"] if native else []), path]
            reference_cmd = [python, "-m", "ethereum_spec_tools.evm_tools", "t8n", "--state.fork", "Cancun",
                             "--state.chainid", "1", "--input.alloc", "stdin", "--input.env", "stdin",
                             "--input.txs", "stdin", "--output.alloc", "stdout", "--output.result", "stdout",
                             "--output.body", "stdout", "--output.basedir", str(tmp)]
            if missing_history:
                for flags in ([], ["--native"]):
                    failed = subprocess.run([RUNNER, "execute", *flags, path], cwd=tmp, capture_output=True)
                    assert failed.returncode and not failed.stdout and b"missing from blockHashes" in failed.stderr
                oracle = subprocess.run(reference_cmd, input=path.read_bytes(), cwd=tmp, capture_output=True)
                assert oracle.returncode and not oracle.stdout
                return
            actual = json.loads(subprocess.check_output(cmd, cwd=tmp))
            reference = json.loads(subprocess.check_output(reference_cmd, input=path.read_bytes(), cwd=tmp))
            assert actual == reference, (code, actual, reference)
            count += len(txs)
            return actual

        # Three envelopes, real signer recovery, access-list duplicate charging,
        # storage clearing/refunds, beneficiary tips and sequential nonce changes.
        access = [(TARGET, (0, 0)), (TARGET, ())]
        compare([tx(0, 0, data=b"\0x"), tx(1, 1, access=access), tx(2, 2, access=access),
                 tx(0, 2), tx(0, 7), tx(2, 3, price=12), tx(0, 4, to=EMPTY)],
                code="5f5f555f5fa000", storage={hx(bytes(32)): "0x77"})
        # Reverted storage/logs, exceptional out of gas and failed transfers.
        compare([tx(0, 0), tx(2, 1, gas=22_000), tx(0, 2, value=10**30), tx(0, 2, gas=21_001, data=b"\xff")],
                code="60015f555f5fa05f5ffd")
        compare([tx(0, 0, price=5), tx(2, 0, priority=18), tx(2, 0, price=9, priority=0),
                 tx(2, 0, price=10**22), tx(0, 0, gas=4_000_001), tx(0, 2**64-1),
                 tx(0, 0, chain=2), tx(0, 0, gas=21_000)])
        compare([tx(2, 0)], alloc={hx(SENDER): dict(balance=hex(10**18), code="0x00")})
        compare([tx(0, 0, to=SENDER), tx(2, 1, to=MINER), tx(1, 2, to=bytes(19)+b"\x04", data=b"hello")])
        env["currentCoinbase"] = hx(SENDER)
        compare([tx(2, 0, priority=0, to=SENDER), tx(0, 1, to=EMPTY)], code="00")
        env["currentCoinbase"] = hx(MINER)
        env["currentBaseFee"] = "0x0"
        # A recovered signer with zero balance can send a zero-fee, zero-value message.
        compare([tx(0, 0, price=0, value=0, key=keys.PrivateKey(bytes.fromhex("55"*32)))])
        env["currentBaseFee"] = "0xa"
        # Environment observations affect storage roots, net gas and accounts.
        compare([tx(2, 0, access=[(TARGET, [1])])], code="3a5f554160015544600255486003556002406004554a600555")
        # Recent but unavailable block hashes are input errors. A zero hash
        # supplied by the caller remains observable as a valid BLOCKHASH.
        compare([tx(0,0)], code="6001405f5500", missing_history=True)
        env["blockHashes"]["0x1"] = hx(bytes(32))
        compare([tx(0,0)], code="6001405f5500")
        # Fund a future address, deploy a runtime, then invoke it in a later transaction.
        created = generate_contract_address(SENDER, 0)
        init = bytes.fromhex("6004600a5f3960045ff3") + bytes.fromhex("60015f55")
        compare([tx(2, 0, to=b"", data=init), tx(1, 1, to=created),
                 tx(0, 2, to=b"", data=bytes.fromhex("5f5ffd")), tx(0, 3, to=b"", data=b"\xfe"),
                 tx(0, 4, to=b"", data=bytes.fromhex("60ef5f5360015ff3")),
                 tx(0, 5, to=b"", gas=54_000, data=bytes.fromhex("6104005ff3")),
                 tx(0, 6, to=b"", data=bytes([0xff])*49153, gas=1_000_000),
                 tx(0, 6, to=b"", data=bytes([0x73])+MINER+bytes([0xff]))],
                alloc={hx(created): {"balance": "0x5"}})
        for occupied in ({"nonce": "0x1"}, {"code": "0x00"}, {"balance": "0x1", "storage": {hx(bytes(32)): "0x1"}}):
            compare([tx(0, 0, to=b"", data=init)], alloc={hx(created): occupied})
        # All envelopes share state, cumulative gas and blob gas accounting.
        hashes = [bytes([1]) + bytes([n])*31 for n in range(7)]
        compare([tx(0, 0, to=b"", data=bytes.fromhex("60015ff3")), tx(3, 1, hashes=hashes[:2]), tx(1, 2),
                 tx(3, 3, hashes=hashes[:5]), tx(3, 3, hashes=hashes[:4]), tx(3, 4), tx(2, 4)],
                code="5f495f556001496001554a600255")
        compare([tx(3, 0, hashes=[]), tx(3, 0, hashes=[bytes(32)]), tx(3, 0, blob_fee=0),
                 tx(3, 0, blob_fee=2**240), tx(3, 0, hashes=hashes), tx(3, 0, to=b""),
                 tx(3, 0, hashes=hashes[:1])])
        # Observe the system call through the canonical deployed beacon contract.
        # The signed transaction reads this block's root and a pre-withdrawal balance.
        timestamp = HISTORY_BUFFER_LENGTH * 2 + 17
        beacon = hx(BEACON_ROOTS_ADDRESS)
        root = hx(bytes(range(32, 64)))
        untouched = bytes.fromhex("44"*20)
        fresh = bytes.fromhex("66"*20)
        def wd(index, recipient, amount):
            return dict(index=hex(index), validatorIndex=hex(411 + index), address=hx(recipient), amount=hex(amount))

        env.update(currentTimestamp=hex(timestamp), parentBeaconBlockRoot=root,
                   withdrawals=[wd(8, EMPTY, 2), wd(9, untouched, 0), wd(10, EMPTY, 3), wd(11, TARGET, 7), wd(12, fresh, 6)])
        ring = {hx((17).to_bytes(32, "big")): "0x01", hx((HISTORY_BUFFER_LENGTH+17).to_bytes(32, "big")): "0xff"}
        alloc = {beacon: {"nonce": "0x1", "code": hx(BEACON_ROOTS_CONTRACT_CODE), "storage": ring},
                 hx(EMPTY): {"balance": "0x7b"}}
        query = "425f5260205f60205f73" + BEACON_ROOTS_ADDRESS.hex() + "5afa505f515f5573" + EMPTY.hex() + "31600155"
        combined = compare([tx(2, 0)], code=query, alloc=alloc)
        state, consensus = combined["alloc"], combined["result"]
        def slot(account, key):
            return int(state[account]["storage"][hx(key.to_bytes(32,"big"))],16)
        assert slot(beacon, 17) == timestamp and slot(beacon, HISTORY_BUFFER_LENGTH+17) == int(root,16)
        assert slot(hx(TARGET), 0) == int(root,16) and slot(hx(TARGET), 1) == 123
        assert int(state[hx(EMPTY)]["balance"],16) == 123 + 5*10**9 and hx(untouched) not in state
        assert int(state[hx(TARGET)]["balance"],16) == 9 + 7*10**9
        assert int(state[hx(fresh)]["balance"],16) == 6*10**9
        assert len(consensus["receipts"]) == 1 and not consensus["rejected"]
        assert consensus["stateRoot"] == "0x9436d37279befede22911d6d602a516e5237c3e21d7d50314b18552b24d668f1"
        assert consensus["withdrawalsRoot"] == "0x63e9bc140e8c80ce302c383fa762294d5f8ebb5a33da72964e02a60b00ac36de"
        print("Beacon-root/withdrawal block state root", consensus["stateRoot"], "withdrawals root", consensus["withdrawalsRoot"])

        # Arbitrary preloaded system code sees the 30M gas budget, base fee,
        # system origin/caller and cold account access. Its LOGs never enter receipts.
        env["withdrawals"] = []
        probe = "5a5f553a60015532600255336003555a4131505a90036004555f5fa0"
        checked = compare([], alloc={beacon: {"nonce": "0x1", "code": "0x"+probe}})
        assert checked["result"]["gasUsed"] == "0x0" and not checked["result"]["receipts"]
        assert int(checked["alloc"][beacon]["storage"][hx(bytes(32))],16) == 30_000_000-2
        failed = compare([], alloc={beacon: {"nonce": "0x1", "code": "0x60015f555f5ffd"}})
        assert "storage" not in failed["alloc"][beacon]
        # An unchecked system message does not run signed-transaction finalization.
        init = "73" + MINER.hex() + "ff"
        system_create = "75" + init + "5f526016600a5ff000"
        created = compare([], alloc={beacon: {"nonce": "0x1", "code": "0x"+system_create}})
        assert created["alloc"][hx(generate_contract_address(BEACON_ROOTS_ADDRESS, 1))]["nonce"] == "0x1"
        env["currentExcessBlobGas"] = hex(40_000_000)
        compare([tx(3, 0), tx(3, 0, blob_fee=10**9)], code="4a5f555f495f52")
    print(f"Compared {count} signed Cancun transactions with EELS, including mixed blocks and rejected indexes.")


if __name__ == "__main__":
    main()
