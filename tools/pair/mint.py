"""Replay the frozen mint entry against complete messages to the published v2-core Pair."""

import argparse
import gzip
import json
from pathlib import Path
import re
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
    cases = [
        # name, first liquidity, observed balances, fee recipient, old k, failed child, static, success, children
        ("initial deposit", True, (200000, 50000), 0, 0, None, False, True, 3),
        ("below minimum", True, (998, 1000), 0, 0, None, False, False, 3),
        ("exact minimum", True, (1000, 1000), 0, 0, None, False, False, 3),
        ("first product overflow", True, (2**128, 2**128), 0, 0, None, False, False, 3),
        ("balanced additional liquidity", False, (202000, 50500), 0, 0, None, False, True, 3),
        ("first asset limits mint", False, (202000, 100000), 0, 0, None, False, True, 3),
        ("second asset limits mint", False, (400000, 50500), 0, 0, None, False, True, 3),
        ("zero shares", False, (200000, 50000), 0, 0, None, False, False, 3),
        ("old k cleared", False, (202000, 50500), 0, 10000, None, False, True, 3),
        ("mint protocol and user shares", False, (202000, 50500), 0xD017, 10000, None, False, True, 3),
        ("fee on at first mint", True, (200000, 50000), 0xD017, 0, None, False, True, 3),
        ("below first reserve", False, (199999, 50000), 0, 0, None, False, False, 2),
        ("first balance refusal", False, (b"asset0", 50100), 0, 0, 0, False, False, 1),
        ("second balance refusal", False, (202000, b"asset1"), 0, 0, 1, False, False, 2),
        ("fee query refusal", False, (202000, 50500), b"factory", 0, 2, False, False, 3),
        ("short fee address", False, (202000, 50500), bytes(31), 0, None, False, False, 3),
        ("positive supply with zero denominator", False, (60000, 60000), 0, 0, None, False, False, 3),
        ("already locked", False, (202000, 50500), 0, 0, None, False, False, 0),
        ("static entry", False, (202000, 50500), 0, 0, None, True, False, 0),
    ]
    fees = 0xD017
    owner = (0xFEED).to_bytes(20, "big")
    dst = (0xD018).to_bytes(20, "big")
    image = {"bytecode": "0x" + lp["blobs"][lp["creation"]], "deployedBytecode": "0x" + runtime.hex()}
    assert (
        keccak(bytes.fromhex(lp["blobs"][lp["creation"]])).hex()
        == "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"
    )
    out = Corpus("Uniswap v2-core v1.0.1 Pair mint", image)
    corpus = out.data
    for name, first, balances, recipient, k, refusal, static, success, children in cases:
        st = restore(out.vm(), lp, root["before"], root["environment"])
        if first:
            for slot in [0, 8, 9, 10, 11, *[int(s, 16) for s in skim["mappingPreimages"]]]:
                st.set_storage(pair, slot, 0)
        if name == "positive supply with zero denominator":
            st.set_storage(pair, 8, 50000 << 112)
        if name == "already locked":
            st.set_storage(pair, 12, 0)
        st.set_storage(pair, 11, k)
        factory = st.get_storage(pair, 5).to_bytes(20, "big")
        for i, bal in enumerate(balances):
            token = st.get_storage(pair, 6 + i).to_bytes(20, "big")
            st.set_code(token, response(bal, refusal == i))
        st.set_code(factory, response(recipient, refusal == 2))
        call = Message(
            10_000_000,
            pair,
            owner,
            0,
            selector("mint(address)") + dst.rjust(32, b"\x00"),
            runtime,
            is_static=static,
        )
        receipt = st.computation_class.apply_message(st, call, BaseTransactionContext(0, owner))
        assert receipt.is_error != success and len(receipt.children) == children, name
        if name == "positive supply with zero denominator":
            frame = corpus["cases"][-1]
            assert (
                frame["status"] == "InvalidInstruction"
                and receipt.get_gas_remaining() == 0
                and not receipt.output
            )
            frame["remainingGas"] = receipt.get_gas_remaining()
        for child, frame in zip(receipt.children, corpus["cases"][-1]["children"], strict=True):
            assert child.msg.is_static and child.msg.sender == pair and not child.msg.should_transfer_value
            frame["kind"] = "staticcall"
    corpus.update(projectedScalars=lp["projectedScalars"], mappingPreimages=dict(skim["mappingPreimages"]))
    for who in (fees, int.from_bytes(dst, "big")):
        corpus["mappingPreimages"][keccak(who.to_bytes(32, "big") + (1).to_bytes(32, "big")).hex()] = [
            hex(who),
            hex(1),
        ]
    original = args.source.read_text()
    section = original[: original.index("  entry burn(to:")]
    source, book = work / "mint.tenet", work / "mint.bendtt"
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
                invalid_empty_failure=cases[i][0] == "positive supply with zero denominator",
            )
            pool.flush(f)
            f.write(claim)
    subprocess.run([args.tenet.resolve(), "kernel", book], check=True)
    start = section.index("  entry mint(to:")
    marks = list(re.finditer(r"\+(?=[a-z])", section[start:]))
    assert len(marks) == 7
    for mark in marks:
        pos = start + mark.start()
        source.write_text(section[:pos] + section[pos + 1 :])
        rejected = subprocess.run(
            [args.tenet.resolve(), "prove", "--check-only", source], text=True, capture_output=True
        )
        assert rejected.returncode == 1 and "live check rejected action.mint" in rejected.stderr
    # A simultaneous binding exposes neither new name until every right side has been read.
    capture = section.replace(
        "+old0, +old1 = U256.from(self.r0), U256.from(self.r1)", "+old0, +old1 = U256.from(self.r0), old0"
    )
    assert capture != section
    source.write_text(capture)
    rejected = subprocess.run(
        [args.tenet.resolve(), "prove", "--check-only", source], text=True, capture_output=True
    )
    assert rejected.returncode == 1 and "unbound contract expression" in rejected.stderr
    counts = sum(len(case["children"]) for case in corpus["cases"])
    print(
        f"Both kernels verified {len(cases)-1} full published mint executions and the empty failure of one gas-exhausting INVALID case, with {counts} child queries across all cases. All seven individual quantity reversions failed."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "source", "anchor-tools"):
        p.add_argument("--" + name, type=Path, required=True)
    with tempfile.TemporaryDirectory() as directory:
        replay(p.parse_args(), Path(directory))
