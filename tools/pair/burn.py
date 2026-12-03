"""Compare the original Pair's public burn with full Cancun receipts and real token transfers."""

import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak
from mint import H, ROOT
from sync import response
from token_stub import selector, token


def mapping_slot(addr):
    return int.from_bytes(keccak(addr.rjust(32, b"\0") + (1).to_bytes(32, "big")), "big")


def replay(args, work):
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, restore

    with gzip.open(ROOT / "uniswap-lp.json.gz") as f:
        lp = json.load(f)
    with gzip.open(ROOT / "uniswap-skim.json.gz") as f:
        skim = json.load(f)
    root = lp["cases"][0]
    pair = bytes.fromhex(root["address"])
    runtime = bytes.fromhex(lp["blobs"][lp["runtime"]])
    owner = int(lp["blobs"][lp["cases"][lp["labels"].index("initial shares")]["data"]][8:], 16).to_bytes(
        20, "big"
    )
    receiver = (0xACED).to_bytes(20, "big")
    caller = (0xABCD).to_bytes(20, "big")
    fee = (0xBEEF9).to_bytes(20, "big")
    cases = [
        # name, LP shares sent to the Pair, two vault balances, kLast, fee switch, mock behavior, success, children
        ("redeem transferred shares", 1000, (200000, 50000), 0, False, "", True, 7),
        ("full user balance", 99000, (200000, 50000), 0, False, "", True, 7),
        ("unequal rounding", 37, (200029, 50107), 0, False, "", True, 7),
        ("fee enabled with share issuance", 2000, (200000, 50000), 10000, True, "", True, 7),
        ("disable existing fee", 500, (200000, 50000), 10000, False, "", True, 7),
        ("unfunded Pair LP balance", 0, (200000, 50000), 0, False, "", False, 3),
        ("first amount floors to zero", 1, (100, 200000), 0, False, "", False, 3),
        ("second amount floors to zero", 1, (200000, 50000), 0, False, "", False, 3),
        ("factory reply refused", 1000, (200000, 50000), 0, False, "factory", False, 3),
        ("first transfer returns false", 1000, (200000, 50000), 0, False, "first false", False, 4),
        ("second transfer reverts", 1000, (200000, 50000), 0, False, "second revert", False, 5),
        ("empty successful token reply", 1000, (200000, 50000), 0, False, "first empty", True, 7),
        ("initial balance query refusal", 1000, (200000, 50000), 0, False, "query", False, 1),
        ("held reserve lock", 1000, (200000, 50000), 0, False, "locked", False, 0),
        ("static burn", 1000, (200000, 50000), 0, False, "static", False, 0),
    ]
    image = {"bytecode": "0x" + lp["blobs"][lp["creation"]], "deployedBytecode": "0x" + runtime.hex()}
    assert (
        keccak(bytes.fromhex(lp["blobs"][lp["creation"]])).hex()
        == "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"
    )
    out = Corpus("Uniswap v2-core v1.0.1 Pair burn", image)
    corpus = out.data
    for label, shares, balances, k, on, mock, success, children in cases:
        st = restore(out.vm(), lp, root["before"], root["environment"])

        def run(who, payload, static=False):
            msg = Message(10_000_000, pair, who, 0, payload, runtime, is_static=static)
            return st.computation_class.apply_message(st, msg, BaseTransactionContext(0, who))

        if shares:
            moved = run(
                owner,
                selector("transfer(address,uint256)") + pair.rjust(32, b"\0") + shares.to_bytes(32, "big"),
            )
            assert not moved.is_error and st.get_storage(pair, mapping_slot(pair)) == shares
            # This genuine LP transfer supplies burn's prestate. The requested root is the later burn.
            corpus["cases"].pop()
        if mock == "locked":
            st.set_storage(pair, 12, 0)
        factory = st.get_storage(pair, 5).to_bytes(20, "big")
        st.set_code(
            factory,
            response(
                b"no fee" if mock == "factory" else (int.from_bytes(fee, "big") if on else 0),
                mock == "factory",
            ),
        )
        st.set_storage(pair, 11, k)
        assets = []
        for i, bal in enumerate(balances):
            addr = st.get_storage(pair, 6 + i).to_bytes(20, "big")
            assets.append(addr)
            # The original v2 LP ERC20 supplies balanceOf and transfer for these
            # two independent token accounts, including real balance writes and Transfer logs.
            code = runtime
            if i == 0 and mock == "first false":
                code = token(bal, bytes(32), False)
            if i == 0 and mock == "first empty":
                code = token(bal, b"", False)
            if i == 0 and mock == "query":
                code = response(b"balance refused", True)
            if i == 1 and mock == "second revert":
                code = token(bal, b"refused", True)
            st.set_code(addr, code)
            st.set_storage(addr, mapping_slot(pair), bal)
        result = run(caller, selector("burn(address)") + receiver.rjust(32, b"\0"), mock == "static")
        assert result.is_error != success and len(result.children) == children, label
        if success:
            assert len(result.output) == 64
        for child, frame in zip(result.children, corpus["cases"][-1]["children"], strict=True):
            assert child.msg.sender == pair and child.msg.value == 0
            if child.msg.is_static:
                assert not child.msg.should_transfer_value
                frame["kind"] = "staticcall"
            else:
                assert child.msg.should_transfer_value
        for i, addr in enumerate(assets):
            received = st.get_storage(addr, mapping_slot(receiver))
            if success and not (i == 0 and mock == "first empty"):
                assert received == int.from_bytes(result.output[32 * i : 32 * (i + 1)], "big") > 0
            else:
                assert received == 0
            assert st.get_storage(addr, mapping_slot(pair)) == balances[i] - received
    corpus.update(projectedScalars=lp["projectedScalars"], mappingPreimages=dict(skim["mappingPreimages"]))
    for addr in (fee, pair):
        corpus["mappingPreimages"][mapping_slot(addr).to_bytes(32, "big").hex()] = [
            hex(int.from_bytes(addr, "big")),
            hex(1),
        ]
    raw = args.source.read_text()
    section = raw[: raw.index("  entry swap(")]
    source, book = work / "burn.tenet", work / "burn.bendtt"
    source.write_text(section)
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    mapping = {1: 1, 2: 2}
    paths = H["mapping_paths"](corpus, mapping)
    pool = H["BytePool"]()
    with book.open("a") as f:
        for i, case in enumerate(corpus["cases"]):
            claim = H["proposition"](
                corpus,
                i,
                case,
                "LiquidityPair",
                13,
                mapping,
                paths,
                pool,
                False,
                {3: int(lp["domainSeparator"], 0)},
            )
            pool.flush(f)
            f.write(claim)
    subprocess.run([args.tenet.resolve(), "kernel", book], check=True)
    start = section.index("  entry burn(")
    marks = list(re.finditer(r"\+(?=[a-z])", section[start:]))
    assert len(marks) == 9
    for mark in marks:
        pos = start + mark.start()
        source.write_text(section[:pos] + section[pos + 1 :])
        rejected = subprocess.run(
            [args.tenet.resolve(), "prove", "--check-only", source], text=True, capture_output=True
        )
        assert rejected.returncode == 1 and "live check rejected action.burn" in rejected.stderr
    counts = sum(len(case["children"]) for case in corpus["cases"])
    print(
        f"Both kernels verified {len(cases)} full published burn executions and {counts} children. All nine individual quantity reversions failed."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "source", "anchor-tools"):
        p.add_argument("--" + name, type=Path, required=True)
    with tempfile.TemporaryDirectory() as directory:
        replay(p.parse_args(), Path(directory))
