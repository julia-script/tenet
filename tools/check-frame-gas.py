#!/usr/bin/env python3
"""Compare native frame gas, refund counters and output to py-evm's Cancun VM."""

import json
from pathlib import Path
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.exceptions import Revert
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.forks.cancun.transaction_context import CancunTransactionContext

ROOT = Path(__file__).resolve().parents[1]
TENET = ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet"
ACCOUNT = bytes(20)


def expected(code, calldata, limit):
    context = ExecutionContext(bytes(20), 0, 0, 0, bytes(32), 0, [], 0, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    state.set_code(ACCOUNT, code)
    state.mark_address_warm(ACCOUNT)
    msg = Message(limit, ACCOUNT, bytes(20), 0, calldata, code)
    result = state.computation_class.apply_message(state, msg, CancunTransactionContext(0, bytes(20), blob_versioned_hashes=[]))
    status = "success"
    if result.is_error:
        status = "revert" if isinstance(result.error, Revert) else "exception"
    return {"status": status, "gasRemaining": result.get_gas_remaining(),
            "refundCounter": result.get_gas_refund(), "output": "0x" + result.output.hex()}


def main():
    cases = {
        "gas opcode": "5a5f5260205ff3",
        "storage reads and dirty resets": "60015f555f54505f5f555f545060025f5500",
        "separate storage keys": "6001600155600260025560026001555f60025500",
        "transient storage": "60095f5d5f5c5f5260205ff3",
        "quadratic expansion": "6001611000536104005f205000",
        "expand overlapping ranges": "60405f5f3760405f60105e60505ff3",
        "log data": "6001600260216020a200",
        "revert after write": "60015f555f5ffd",
        "arithmetic and exponent": "61010060020a5f5260205ff3",
        "zero length at maximum offset": "5f7f" + "ff" * 32 + "f3",
        "unaffordable expansion": "60017f" + "ff" * 32 + "f3",
        "underflow": "01",
        "invalid instruction": "fe",
        "jump into data": "600156",
        "failed return data copy": "60015f5f3e",
        "repeated cold/warm account": "61234531506123453b505f3f5f5260205ff3",
        "copy account code": "60215f5f5f3c60215ff3",
        "logically empty external account": "5f5f5f5f5f6123455af15000",
        "unfunded payment to a warm empty precompile account": "5f5f5f5f600160045af15000",
        "unaffordable payment": "5f5f5f5f60016123455af15000",
        "delegate call to empty account": "5f5f5f5f6123455af45000",
        "callcode with zero balance": "5f5f5f5f60016123455af25000",
        "identity precompile": "60405f5f3760405f60405f60045afa5060405ff3",
        "precompile low gas": "60205f60405f60026001fa505a5f5260205ff3",
        "precompile ecrecover": "60205f5f5f60015afa505a5f5260205ff3",
        "cold selfdestruct beneficiary": "612345ff",
        "warm selfdestruct beneficiary": "6004ff",
        "self beneficiary": "30ff",
        "invalid opcode": "ef",
        "empty block fields": "5f4041494a185f5260205ff3",
        "gas stipend guard": "5f5f5500",
    }
    for status, end in [("return", "00"), ("revert", "5f5ffd")]:
        parent = bytes.fromhex("5f5f5f5f5f305af1505f545000")
        prefix = bytes([0x36, 0x15, 0x60, 5 + len(parent), 0x57])
        cases[f"nested {status} storage warmth"] = (prefix + parent).hex() + "5b60015f55" + end
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "input"
        program = Path(directory) / "code"
        calldata = bytes(range(64))
        path.write_bytes(calldata)
        count = 0
        for name, hex_code in cases.items():
            code = bytes.fromhex(hex_code)
            program.write_bytes(code)
            reference = expected(code, calldata, 1_000_000)
            cost = 1_000_000 - reference["gasRemaining"]
            for gas in sorted({0, 2304, 2305, max(0, cost - 1), cost, cost + 1, 1_000_000}):
                answer = json.loads(subprocess.check_output([TENET, "frame", program, path, "--gas", str(gas)]))
                oracle = expected(code, calldata, gas)
                assert answer == oracle, (name, gas, answer, oracle)
                count += 1
        print(f"Matched py-evm on {count} Cancun frame gas cases.")


if __name__ == "__main__":
    main()
