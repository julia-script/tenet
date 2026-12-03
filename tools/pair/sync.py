"""Compare reserve and cumulative-price updates with the published Uniswap Pair."""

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
from token_stub import selector

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "uniswap-sync.json.gz"


def response(value, revert):
    raw = value if isinstance(value, bytes) else value.to_bytes(32, "big")
    return bytes([0x60, len(raw), 0x60, 10, 0x5F, 0x39, 0x60, len(raw), 0x5F, 0xFD if revert else 0xF3]) + raw


def record(tools, output):
    sys.path.insert(0, str(tools.resolve()))
    from anchor_observations import Corpus, canonical, restore

    with gzip.open(ROOT / "uniswap-lp.json.gz") as f:
        lp = json.load(f)
    with gzip.open(ROOT / "uniswap-skim.json.gz") as f:
        skim = json.load(f)
    root = lp["cases"][0]
    pair = bytes.fromhex(root["address"])
    runtime = bytes.fromhex(lp["blobs"][lp["runtime"]])
    image = {"bytecode": "0x" + lp["blobs"][lp["creation"]], "deployedBytecode": "0x" + runtime.hex()}
    corpus = Corpus("Uniswap v2-core v1.0.1 Pair sync", image)
    maxi = 2**112 - 1
    # The initial reserves are 200000 and 50000. The policy reports the expected
    # number of completed queries independently of whether the parent committed.
    prior = root["environment"]["timestamp"]
    cases = [
        ("same timestamp", prior, (200_000, 50_000), None, True, 2),
        ("updated reserves", prior, (200_111, 49_000), None, True, 2),
        ("cumulative prices", prior + 3, (210_000, 51_000), None, True, 2),
        ("timestamp and price wrap", 2**32 + 1, (1, 1), None, True, 2),
        ("empty prior reserves", prior + 4, (0, 2), None, True, 2),
        ("largest reserves", prior, (maxi, maxi - 1), None, True, 2),
        ("first reserve overflow", prior, (maxi + 1, 0), None, False, 2),
        ("second reserve overflow", prior, (0, maxi + 1), None, False, 2),
        ("first query reverts", prior, (b"first", 0), 0, False, 1),
        ("second query reverts", prior, (1, b"second"), 1, False, 2),
        ("trailing balance bytes", prior, ((17).to_bytes(32, "big") + b"tail", 210), None, True, 2),
        ("short balance", prior, (b"\x01", 0), None, False, 1),
        ("locked", prior, (0, 0), None, False, 0),
        ("static", prior, (0, 0), None, False, 0),
    ]
    owner = (0xFEED).to_bytes(20, "big")
    for label, timestamp, balances, fail_at, success, children in cases:
        env = dict(root["environment"], timestamp=timestamp)
        state = restore(corpus.vm(), lp, root["before"], env)
        if label == "timestamp and price wrap":
            state.set_storage(pair, 8, 200_000 + (50_000 << 112) + ((2**32 - 1) << 224))
            state.set_storage(pair, 9, 2**256 - 2)
            state.set_storage(pair, 10, 2**256 - 1)
        if label == "empty prior reserves":
            state.set_storage(pair, 8, 200_000 + (prior << 224))
        if label == "locked":
            state.set_storage(pair, 12, 0)
        for i, balance in enumerate(balances):
            asset = state.get_storage(pair, 6 + i).to_bytes(20, "big")
            state.set_code(asset, response(balance, i == fail_at))
        static = label == "static"
        msg = Message(3_000_000, pair, owner, 0, selector("sync()"), runtime, is_static=static)
        result = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, owner))
        assert result.is_error != success and len(result.children) == children, label
        assert len(result.get_log_entries()) == int(success)
        for child, frame in zip(result.children, corpus.data["cases"][-1]["children"], strict=True):
            assert not static and child.msg.is_static and not child.msg.should_transfer_value
            assert child.msg.sender == pair and child.msg.to == child.msg.storage_address
            frame["kind"] = "staticcall"
    corpus.data.update(
        labels=[row[0] for row in cases],
        projectedScalars=lp["projectedScalars"],
        domainSeparator=lp["domainSeparator"],
        mappingPreimages=skim["mappingPreimages"],
    )
    with output.open("wb") as fp, gzip.GzipFile(filename="", mode="wb", fileobj=fp, mtime=0) as gz:
        gz.write(canonical(corpus.data))


def check(args):
    raw = args.source.read_text()
    section = (
        raw[: raw.index("def sqrt(")]
        + raw[raw.index("contract LiquidityPair:") : raw.index("  action mintFee(")]
        + raw[raw.index("  entry skim(") :]
    )
    with gzip.open(CORPUS) as f:
        corpus = json.load(f)
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "sync.tenet"
        source.write_text(section)
        subprocess.run(
            [
                sys.executable,
                ROOT.parent / "check-uniform-anchors.py",
                "--tenet",
                args.tenet,
                "--source",
                source,
                "--corpus",
                CORPUS,
                "--state",
                "LiquidityPair",
                "--fields",
                "13",
                "--mapping",
                "1:1:1",
                "--mapping",
                "2:2:2",
                "--constant-slot",
                "3:" + corpus["domainSeparator"],
                "--check-negative",
            ],
            check=True,
        )
        begin, end = section.index("  action update("), section.index("  entry skim(")
        marks = list(re.finditer(r"\+(?=[a-z])", section[begin:end]))
        if len(marks) != 6:
            raise ValueError("expected the six reviewed reserve-update quantities")
        for mark in marks:
            at = begin + mark.start()
            source.write_text(section[:at] + section[at + 1 :])
            result = subprocess.run(
                [args.tenet, "prove", "--check-only", source], text=True, capture_output=True
            )
            if result.returncode != 1 or "live check rejected private.update" not in result.stderr:
                raise ValueError("removing a reviewed update quantity must fail its live check")
        print("All six one-quantity reversions failed at update.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check_args = commands.add_parser("check")
    check_args.add_argument("--tenet", required=True, type=Path)
    check_args.add_argument("--source", required=True, type=Path)
    rec = commands.add_parser("record")
    rec.add_argument("--anchor-tools", required=True, type=Path)
    rec.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "record":
        record(args.anchor_tools, args.output)
    else:
        check(args)


if __name__ == "__main__":
    main()
