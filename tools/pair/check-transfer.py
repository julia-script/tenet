"""Compare the checked Pair sendToken operation with the original skim path on Cancun."""
import argparse
import gzip
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
anchors = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
data, apps, word = (anchors[k] for k in ("data", "applications", "word"))
pair, owner, dst, asset0, asset1 = (v.to_bytes(20, "big") for v in range(0xc001, 0xc006))
amount = 12345


def selector(signature):
    return keccak(signature.encode())[:4]


def token(balance, reply, refused):
    # balanceOf returns a chosen word; transfer returns/reverts with the exact reply.
    prefix = bytes.fromhex("5f3560e01c63") + selector("balanceOf(address)") + b"\x14"
    tail = b"\x5b\x61" + balance.to_bytes(2, "big") + bytes.fromhex("5f5260205ff3")
    # The selector branch has a three-byte jump and a ten-byte return/revert arm.
    dest = len(prefix) + 3 + 10
    transfer = bytes([0x60, len(reply), 0x60, dest + len(tail), 0x5f, 0x39,
                      0x60, len(reply), 0x5f, 0xfd if refused else 0xf3])
    return prefix + bytes([0x60, dest, 0x57]) + transfer + tail + reply


def skim(code, reply, refused):
    ctx = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
    state.set_code(pair, code)
    for address, slot, balance, response, fail in (
        (asset0, 6, amount, reply, refused), (asset1, 7, 0, b"", False)
    ):
        state.set_storage(pair, slot, int.from_bytes(address, "big"))
        state.set_code(address, token(balance, response, fail))
    state.set_storage(pair, 12, 1)  # unlocked
    msg = Message(3_000_000, pair, owner, 0, selector("skim(address)") + dst.rjust(32, b"\0"), code)
    result = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, owner))
    balance, transfer = result.children[:2]
    assert balance.msg.is_static and balance.output == amount.to_bytes(32, "big")
    assert not transfer.msg.is_static and transfer.msg.to == asset0 and transfer.msg.sender == pair
    assert transfer.msg.data == selector("transfer(address,uint256)") + dst.rjust(32, b"\0") + amount.to_bytes(32, "big")
    assert transfer.msg.value == 0 and transfer.is_error == refused and transfer.output == reply
    assert len(result.children) == (2 if result.is_error else 4)
    if not result.is_error:
        assert all(not child.is_error for child in result.children)
    return transfer, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    tool = args.tenet.resolve()
    raw = args.source.read_text()
    before = raw[:raw.index("event Transfer{")]
    action = raw[raw.index("  action sendToken("):raw.index("  action update(")]
    source = (before + "contract Transfers:\n  state:\n    last: U256\n" + action +
              "  entry probe(token: Address, to: Address, n: U256):\n    do Tx<Transfers,Unit>:\n"
              "      self.sendToken(token,to,n)\n")
    with gzip.open(TOOLS / "pair/uniswap-lp.json.gz") as f:
        corpus = json.load(f)
    runtime = anchors["blob"](corpus, corpus["runtime"])
    zero = word(0, 256)
    addr = lambda value: word(int.from_bytes(value, "big"), 160)
    initial = data("Transfers", zero)
    env = data("chain_3a_Env", addr(owner), zero, zero, word(1, 256), addr(pair), word(1, 256), data("False"))
    fuel = data("Zero")
    for _ in range(4):
        fuel = data("Succ", fuel)
    inputs = selector("probe(address,address,uint256)") + asset0.rjust(32,b"\0") + dst.rjust(32,b"\0") + amount.to_bytes(32,"big")
    cases = [(b"", False, True), (b"", True, False), (b"reason", True, False),
             (b"\1", False, False), (b"\xff"*31, False, False), (bytes(32), False, False),
             ((1).to_bytes(32,"big"), False, True), ((2).to_bytes(32,"big"), False, True),
             (bytes(32)+b"\xff", False, False), ((3).to_bytes(32,"big")+b"tail", False, True)]
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        subject, staged, book = (temp / name for name in ("send.tenet", "observe.tenet", "send.bendtt"))
        subject.write_text(source)
        native = dict(os.environ, PATH="/nonexistent")
        native.pop("TENET_BEND", None)
        subprocess.run([tool, "prove", "--check-only", subject], env=native, check=True)
        anchors["export_observer"](tool, subject, staged, book)
        pool = anchors["BytePool"]()
        with book.open("a") as out:
            for i, (reply, refused, success) in enumerate(cases):
                transfer, result = skim(runtime, reply, refused)
                assert result.is_error != success, i
                outcome = (data("AnchorReverted", pool.bytes(result.output)) if result.is_error else
                           data("AnchorComplete", initial, pool.bytes(result.output)))
                request = data("trace_3a_Request", addr(transfer.msg.to), zero, pool.bytes(bytes(transfer.msg.data)))
                trace = anchors["listed"]([data("AnchorPaid", initial, request)])
                raw_reply = data("trace_3a_Bad" if refused else "trace_3a_Good", pool.bytes(transfer.output))
                answers = data("AnchorAnswer", initial, zero, raw_reply, data("AnchorEmpty"))
                observed = apps("observed__entry", initial, zero, env, pool.bytes(inputs))
                lhs = apps("anchor__observe", "-Transfers", fuel, observed, answers)
                rhs = data("AnchorReceipt", outcome, trace, data("Nil"))
                pool.flush(out)
                out.write(f"PairTransfer{i} : {{{lhs} == {rhs} : (AnchorReceipt -Transfers)}} = {{==}}\n")
        subprocess.run([tool, "kernel", book], check=True)
        for old, new, required in [
            ("Good{+data}", "Good{data}", "live check rejected private.sendToken"),
            ("Asset.transfer(to,n)", "Asset.balanceOf(to)", ""),
            ("Asset.transfer(to,n)", "Asset.transfer(n,to)", ""),
        ]:
            assert old in source
            subject.write_text(source.replace(old,new))
            result = subprocess.run([tool, "prove", "--check-only", subject], env=native,
                                    capture_output=True, text=True)
            if result.returncode != 1 or required not in result.stderr:
                raise ValueError(f"expected rejection for {new}")
    print("Both kernels checked all ten original skim token-transfer outcomes.")


if __name__ == "__main__":
    main()
