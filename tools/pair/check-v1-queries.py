"""Compare the Pair's v1 word and address reply decoding with its published runtime."""

import argparse
import gzip
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak
from sync import response
from token_stub import selector

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
H = runpy.run_path(str(ROOT.parent / "check-uniform-anchors.py"))
data, apps, word = (H[name] for name in ("data", "applications", "word"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("tenet", "source", "anchor-tools"):
        parser.add_argument("--" + k, type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, restore

    raw = args.source.read_text()
    lines = raw.splitlines()
    ask_balance = next(s.strip() for s in lines if "b0: U256 <- Tx.ask(Asset.balanceOf(Tx.address())" in s)
    ask_fee = next(s.strip() for s in lines if "recipient: Address <- Tx.ask(Factory.feeTo()" in s)
    source = (
        raw[: raw.index("event Transfer{")]
        + "contract Queries:\n  state:\n    asset0: Address\n    source: Address\n"
        + "  entry probe() -> U256:\n    do Tx<Queries,U256>:\n      "
        + ask_balance
        + "\n      return b0\n"
        + "  entry fee() -> Address:\n    do Tx<Queries,Address>:\n      "
        + ask_fee
        + "\n      return recipient\n"
    )
    with gzip.open(ROOT / "uniswap-lp.json.gz") as fp:
        lp = json.load(fp)
    root = lp["cases"][0]
    pair = bytes.fromhex(root["address"])
    owner = (0xABCD).to_bytes(20, "big")
    runtime = bytes.fromhex(lp["blobs"][lp["runtime"]])
    image = {"bytecode": "0x" + lp["blobs"][lp["creation"]], "deployedBytecode": "0x" + runtime.hex()}
    cases = [
        ("probe", (50).to_bytes(32, "big") + b"tail", False, 50),
        ("probe", bytes(32) + bytes(64), False, 0),
        ("probe", bytes(31), False, None),
        ("probe", b"failure", True, None),
        ("fee", bytes(36), False, 0),
        ("fee", (2**255 + 0x7777).to_bytes(32, "big") + b"tail", False, 0x7777),
        ("fee", (2**200).to_bytes(32, "big"), False, 0),
        ("fee", bytes(31), False, None),
        ("fee", b"fee failure", True, None),
    ]
    addr = lambda v: word(int.from_bytes(v, "big"), 160)
    zero = word(0, 256)
    fuel = data("Zero")
    for _ in range(4):
        fuel = data("Succ", fuel)
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        subj, staged, book = work / "query.tenet", work / "observed.tenet", work / "v1.bendtt"
        subj.write_text(source)
        H["export_observer"](tool, subj, staged, book)
        prefix_size = book.stat().st_size
        pool = H["BytePool"]()
        for i, (name, payload, refused, expected) in enumerate(cases):
            c = Corpus("Uniswap v2-core v1.0.1 query", image)
            s = restore(c.vm(), lp, root["before"], root["environment"])
            factory, asset0, asset1 = (s.get_storage(pair, k).to_bytes(20, "big") for k in (5, 6, 7))
            s.set_code(asset0, response(payload if name == "probe" else 202000, refused and name == "probe"))
            s.set_code(asset1, response(50500, False))
            s.set_code(factory, response(payload if name == "fee" else 0, refused and name == "fee"))
            s.set_storage(pair, 11, 1)
            raw_input = (
                selector("sync()") if name == "probe" else selector("mint(address)") + owner.rjust(32, b"\0")
            )
            msg = Message(3_000_000, pair, owner, 0, raw_input, runtime)
            res = s.computation_class.apply_message(s, msg, BaseTransactionContext(0, owner))
            foreign = res.children[0 if name == "probe" else 2]
            assert foreign.msg.is_static and foreign.is_error == refused and foreign.output == payload
            assert res.is_error == (expected is None)
            start = data("Queries", addr(asset0), addr(factory))
            if res.is_error:
                result = data("AnchorReverted", pool.bytes(res.output))
            else:
                if name == "probe":
                    # Original sync commits the exact decoded first token balance.
                    observed = s.get_storage(pair, 8) & (2**112 - 1)
                else:
                    # Mint an LP protocol fee by making the old kLast smaller
                    # than the reserve product. A nonzero fee recipient appears
                    # in the first of two LP mint Transfer logs.
                    transfer_topic = int.from_bytes(keccak(b"Transfer(address,address,uint256)"), "big")
                    transfers = [
                        topics
                        for emitter, topics, _ in res.get_log_entries()
                        if emitter == pair and topics[0] == transfer_topic
                    ]
                    assert len(transfers) in (1, 2) and transfers[-1][2] == int.from_bytes(owner, "big")
                    observed = transfers[0][2] if len(transfers) == 2 else 0
                assert observed == expected
                result = data("AnchorComplete", start, pool.bytes(observed.to_bytes(32, "big")))
            assert foreign.msg.to == (asset0 if name == "probe" else factory)
            req = data("trace_3a_Query", addr(foreign.msg.to), pool.bytes(bytes(foreign.msg.data)))
            calls = H["listed"]([data("AnchorAsked", start, req)])
            rhs = data("AnchorReceipt", result, calls, data("Nil"))
            reply = data("trace_3a_Bad" if refused else "trace_3a_Good", pool.bytes(payload))
            ans = data("AnchorAnswer", start, zero, reply, data("AnchorEmpty"))
            e = root["environment"]
            env = data(
                "chain_3a_Env",
                addr(owner),
                zero,
                word(e["timestamp"], 256),
                word(e["block"], 256),
                addr(pair),
                word(e["chain"], 256),
                data("False"),
            )
            tree = apps("observed__entry", start, zero, env, pool.bytes(selector(name + "()")))
            left = apps("anchor__observe", "-Queries", fuel, tree, ans)
            with book.open("a") as fp:
                pool.flush(fp)
                fp.write(f"OriginalQuery{i} : {{{left} == {rhs} : (AnchorReceipt -Queries)}} = {{==}}\n")
        subprocess.run([tool, "kernel", book], check=True)
        # The unannotated interface is the strict canonical policy. A long
        # successful balance reply must refute its first original-frame goal.
        subj.write_text(source.replace("@abi(solidity_v1)\n", ""))
        strict = work / "strict.bendtt"
        H["export_observer"](tool, subj, staged, strict)
        with strict.open("ab") as f:
            f.write(book.read_bytes()[prefix_size:])
        bad_default = subprocess.run([tool, "kernel", strict], capture_output=True, text=True)
        if bad_default.returncode != 1 or "rejected OriginalQuery0" not in bad_default.stderr:
            raise ValueError("canonical decoding must refuse the trailing balance result")
        subj.write_text(source.replace("@abi(solidity_v1)", "@abi(unknown)"))
        bad = subprocess.run([tool, "prove", "--check-only", subj], capture_output=True)
        assert bad.returncode == 1
    print("Both kernels checked nine Solidity v1 external reply outcomes against original mint and sync.")


if __name__ == "__main__":
    main()
