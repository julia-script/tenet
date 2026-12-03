"""Record or check complete Pair skim frames starting from a real two-sided mint."""
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from eth_hash.auto import keccak
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from token_stub import selector, token

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "uniswap-skim.json.gz"


def record(tools, output):
    sys.path.insert(0, str(tools.resolve()))
    from anchor_observations import Corpus, canonical, restore
    with gzip.open(ROOT / "uniswap-lp.json.gz") as fp:
        lp = json.load(fp)
    root = lp["cases"][0]
    address = bytes.fromhex(root["address"])
    runtime = bytes.fromhex(lp["blobs"][lp["runtime"]])
    image = {"bytecode": "0x"+lp["blobs"][lp["creation"]], "deployedBytecode": "0x"+runtime.hex()}
    corpus = Corpus("Uniswap v2-core v1.0.1 Pair skim", image)
    ok = (1).to_bytes(32,"big")
    cases = [
        ("both surpluses", (123,45), (ok,ok), None, False, True, 4),
        ("empty and trailing returns", (0,1), (b"",ok+b"tail"), None, False, True, 4),
        ("zero surpluses", (0,0), (ok,ok), None, False, True, 4),
        ("reserve0 exceeds balance", (-1,0), (ok,ok), None, False, False, 1),
        ("reserve1 exceeds balance", (2,-1), (ok,ok), None, False, False, 3),
        ("first transfer reverts", (2,2), (b"token refusal",ok), 0, False, False, 2),
        ("second transfer reverts", (4,1), (ok,b"no"), 1, False, False, 4),
        ("first returns short", (2,2), (b"\1",ok), None, False, False, 2),
        ("second returns false", (2,2), (ok,bytes(32)), None, False, False, 4),
        ("locked", (2,2), (ok,ok), None, False, False, 0),
        ("static", (2,2), (ok,ok), None, True, False, 0),
    ]
    labels = []
    owner, dst = (n.to_bytes(20,"big") for n in (0xfeed,0xfed0))
    for name, deltas, replies, refused, static, success, calls in cases:
        state = restore(corpus.vm(), lp, root["before"],root["environment"])
        packed = state.get_storage(address,8)
        if name == "locked":
            state.set_storage(address,12,0)
        for i, (delta, reply) in enumerate(zip(deltas,replies)):
            asset = state.get_storage(address,6+i).to_bytes(20,"big")
            reserve = (packed >> (112*i)) & (2**112-1)
            state.set_code(asset,token(reserve+delta,reply,refused == i))
        raw = selector("skim(address)") + dst.rjust(32,b"\0")
        msg = Message(3_000_000,address,owner,0,raw,runtime,is_static=static)
        result = state.computation_class.apply_message(state,msg,BaseTransactionContext(0,owner))
        assert result.is_error != success and len(result.children) == calls, name
        # The upstream recorder labels all message children "call". A mutable
        # parent can enter its own callee with a fresh static flag only via
        # STATICCALL. The static skim exits at its lock write and has no children.
        for child, frame in zip(result.children, corpus.data["cases"][-1]["children"], strict=True):
            assert not static and child.msg.sender == address and child.msg.to == child.msg.storage_address
            if child.msg.is_static:
                assert not child.msg.should_transfer_value and child.msg.value == 0
                frame["kind"] = "staticcall"
            else:
                assert child.msg.should_transfer_value
        labels.append(name)
    # The initial mint credits its recipient and the zero address. Neither key
    # appears in a skim transfer; retain and verify their physical slot preimages.
    shares_case = lp["cases"][lp["labels"].index("initial shares")]
    owner = int(lp["blobs"][shares_case["data"]][8:], 16)
    shares = {keccak(key.to_bytes(32, "big")+(1).to_bytes(32, "big")).hex(): [hex(key), "0x1"]
              for key in (0, owner)}
    corpus.data.update(labels=labels, projectedScalars=lp["projectedScalars"],
                       domainSeparator=lp["domainSeparator"], mappingPreimages=shares)
    with output.open("wb") as fp, gzip.GzipFile(filename="",mode="wb",fileobj=fp,mtime=0) as gz:
        gz.write(canonical(corpus.data))


def check(args):
    raw = args.source.read_text()
    section = (raw[:raw.index("event Mint{")] + raw[raw.index("def add<"):raw.index("def sqrt(")] +
               raw[raw.index("contract LiquidityPair:"):raw.index("  action update(")] +
               raw[raw.index("  entry skim("):raw.index("  entry sync(")])
    with gzip.open(CORPUS) as f:
        corpus = json.load(f)
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory)/"skim.tenet"
        source.write_text(section)
        subprocess.run([sys.executable, ROOT.parent/"check-uniform-anchors.py", "--tenet",args.tenet,
                        "--source",source,"--corpus",CORPUS,"--state","LiquidityPair","--fields","13",
                        "--mapping","1:1:1","--mapping","2:2:2", "--constant-slot","3:"+corpus["domainSeparator"],
                        "--check-negative"],check=True)
        assert section.count("entry skim(+to:") == 1
        source.write_text(section.replace("entry skim(+to:","entry skim(to:"))
        result = subprocess.run([args.tenet,"prove","--check-only",source],text=True,capture_output=True)
        if result.returncode != 1 or "live check rejected action.skim" not in result.stderr:
            raise ValueError("using the same affine recipient in both transfers must fail")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("check")
    replay.add_argument("--tenet",required=True,type=Path)
    replay.add_argument("--source",required=True,type=Path)
    capture = commands.add_parser("record")
    capture.add_argument("--anchor-tools",required=True,type=Path)
    capture.add_argument("--output",required=True,type=Path)
    args = parser.parse_args()
    if args.command == "record":
        record(args.anchor_tools,args.output)
    else:
        check(args)


if __name__ == "__main__":
    main()
