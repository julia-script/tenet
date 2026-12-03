"""Compare the frozen protocol-fee action against Uniswap's original private function."""

import argparse
import gzip
import hashlib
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
CLOSURE = "d6010d464684ea4227f7362d880a933cbb4abe182636b073ea345cf15f37f7b0"


def library(contracts, compiler, out):
    sources = {}

    def load(path):
        path = path.resolve()
        name = path.relative_to(contracts).as_posix()
        if name in sources:
            return
        source = path.read_text()
        sources[name] = source
        for imported in re.findall(r"""(?m)^import ['"](.+?)['"];""", source):
            load(path.parent / imported)

    load(contracts / "UniswapV2Pair.sol")
    data = b"".join(k.encode() + b"\0" + v.encode() + b"\0" for k, v in sorted(sources.items()))
    if hashlib.sha256(data).hexdigest() != CLOSURE:
        raise ValueError("Uniswap Pair source closure differs from v1.0.1")
    name = "UniswapV2Pair.sol"
    # Add an ABI entry for the private function. Its original body and visibility are unchanged.
    source = sources[name].rstrip()
    assert source.endswith("}")
    sources[name] = (
        source[:-1]
        + """
        function fee(uint a, uint b) external returns (bool) {
            require(a < 2**112 && b < 2**112);
            return _mintFee(uint112(a),uint112(b));
        }
    }"""
    )
    req = {
        "language": "Solidity",
        "sources": {k: {"content": v} for k, v in sources.items()},
        "settings": {
            "evmVersion": "istanbul",
            "optimizer": {"enabled": True, "runs": 999999},
            "outputSelection": {name: {"UniswapV2Pair": ["evm.deployedBytecode.object"]}},
        },
    }
    with out.open("w+") as f:
        subprocess.run([compiler, "--standard-json"], input=json.dumps(req), text=True, stdout=f, check=True)
        f.seek(0)
        compiled = json.load(f)
    return bytes.fromhex(compiled["contracts"][name]["UniswapV2Pair"]["evm"]["deployedBytecode"]["object"])


def check(args, work):
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, restore

    with gzip.open(ROOT / "uniswap-lp.json.gz") as f:
        lp = json.load(f)
    with gzip.open(ROOT / "uniswap-skim.json.gz") as f:
        skim = json.load(f)
    root = lp["cases"][0]
    pair = bytes.fromhex(root["address"])
    published = bytes.fromhex(lp["blobs"][lp["runtime"]])
    runtime = library(args.contracts.resolve(), args.solc.resolve(), work / "output.json")
    image = {"bytecode": "0x", "deployedBytecode": "0x" + runtime.hex()}
    captures = Corpus("Protocol fee from pinned Uniswap v2-core", image)
    owner = (0xFEED).to_bytes(20, "big")
    receiver = 0xC0FFEE
    word = lambda n: n.to_bytes(32, "big")
    # Reserve parameters are always uint112 in the published entry paths.
    cases = [
        ("off, empty invariant", 0, 0, 200000, 50000, 100000, False, False, True),
        ("off, clear stored invariant", 0, 100, 200000, 50000, 100000, False, False, True),
        ("on, empty invariant", receiver, 0, 200000, 50000, 100000, False, False, True),
        ("unchanged root", receiver, 10**10, 200000, 50000, 100000, False, False, True),
        ("lower root", receiver, 10**10, 20000, 5000, 100000, False, False, True),
        ("mint protocol shares", receiver, 10000, 200000, 50000, 100000, False, False, True),
        ("floor tiny fee to zero", receiver, 10000, 200000, 50000, 1, False, False, True),
        (
            "trailing address bytes",
            word(2**200 + receiver) + b"tail",
            10000,
            200000,
            50000,
            100000,
            False,
            False,
            True,
        ),
        ("refused factory", b"factory", 0, 200000, 50000, 100000, True, False, False),
        ("short reply", bytes(31), 0, 200000, 50000, 100000, False, False, False),
        ("numerator overflow", receiver, 1, 25, 4, 2**256 - 1, False, False, False),
        ("static fee mint", receiver, 10000, 200000, 50000, 100000, False, True, False),
    ]
    mint_logs = 0
    for label, answer, k, old0, old1, supply, bad, static, success in cases:

        def start(corpus, code):
            st = restore(corpus.vm(), lp, root["before"], root["environment"])
            st.set_code(pair, code)
            st.set_storage(pair, 0, supply)
            st.set_storage(pair, 11, k)
            packed = st.get_storage(pair, 8)
            st.set_storage(pair, 8, (packed >> 224 << 224) | (old1 << 112) | old0)
            factory = st.get_storage(pair, 5).to_bytes(20, "big")
            st.set_code(factory, response(answer, bad))
            for i, balance in enumerate((old0, old1)):
                token = st.get_storage(pair, 6 + i).to_bytes(20, "big")
                st.set_code(token, response(2 * balance, False))
            return st

        def enter(st, raw, code, static):
            msg = Message(10_000_000, pair, owner, 0, raw, code, is_static=static)
            return st.computation_class.apply_message(st, msg, BaseTransactionContext(0, owner))

        st = start(captures, runtime)
        result = enter(st, selector("fee(uint256,uint256)") + word(old0) + word(old1), runtime, static)
        assert result.is_error != success and len(result.children) == 1, label
        child = result.children[0]
        assert child.msg.is_static and child.msg.sender == pair and not child.msg.should_transfer_value
        captures.data["cases"][-1]["children"][0]["kind"] = "staticcall"
        # In the unmodified published runtime, the protocol Transfer is a prefix of mint's committed logs.
        if success and supply > 1:
            original = Corpus(
                "original Pair mint", {"bytecode": "0x", "deployedBytecode": "0x" + published.hex()}
            )
            original_st = start(original, published)
            mint = enter(original_st, selector("mint(address)") + owner.rjust(32, b"\0"), published, False)
            assert not mint.is_error and len(mint.children) == 3, label
            assert child.output == mint.children[2].output and child.msg.data == mint.children[2].msg.data
            fees = [
                entry
                for entry in mint.get_log_entries()
                if entry[1][0] == int.from_bytes(keccak(b"Transfer(address,address,uint256)"), "big")
                and entry[1][2] == receiver
            ]
            assert list(result.get_log_entries()) == fees, label
            mint_logs += 1
    corpus = captures.data
    corpus.update(
        projectedScalars=lp["projectedScalars"],
        domainSeparator=lp["domainSeparator"],
        mappingPreimages=skim["mappingPreimages"],
    )
    key = keccak(word(receiver) + word(1)).hex()
    corpus["mappingPreimages"][key] = [hex(receiver), hex(1)]
    raw = args.source.read_text()
    section = (
        raw[: raw.index("  entry mint(to:")]
        + """  entry fee(a: U256,b: U256) -> Bool:
    do Tx<LiquidityPair,Bool>:
      on: Bool <- self.mintFee(a,b)
      return on
"""
    )
    source = work / "fee.tenet"
    source.write_text(section)
    book = work / "fee.bendtt"
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    pool = H["BytePool"]()
    mapping = {1: 1, 2: 2}
    paths = H["mapping_paths"](corpus, mapping)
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
    begin, end = section.index("  action mintFee("), section.index("  entry fee(")
    marks = list(re.finditer(r"\+(?=[a-z])", section[begin:end]))
    assert len(marks) == 5
    for mark in marks:
        pos = begin + mark.start()
        source.write_text(section[:pos] + section[pos + 1 :])
        reject = subprocess.run(
            [args.tenet.resolve(), "prove", "--check-only", source], capture_output=True, text=True
        )
        assert reject.returncode == 1 and "live check rejected private.mintFee" in reject.stderr
    # A private Bool result cannot be bound as a word, even when the word type
    # is also the declared public return type and the binder is otherwise used consistently.
    wrong = section[end:].replace(
        "entry fee(a: U256,b: U256) -> Bool:", "entry fee(a: U256,b: U256) -> U256:"
    )
    wrong = wrong.replace("do Tx<LiquidityPair,Bool>:", "do Tx<LiquidityPair,U256>:")
    source.write_text(section[:end] + wrong.replace("on: Bool <- self.mintFee(", "on: U256 <- self.mintFee("))
    reject = subprocess.run(
        [args.tenet.resolve(), "prove", "--check-only", source], capture_output=True, text=True
    )
    if reject.returncode != 1 or "native type check rejected action.fee" not in reject.stderr:
        raise ValueError("a private action bound at a different result type must fail")
    print(
        f"Both kernels checked {len(cases)} original private fee executions. {mint_logs} complete published mints agreed on protocol transfers. All five individual quantity reversions failed."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "source", "anchor-tools", "solc", "contracts"):
        p.add_argument("--" + name, type=Path, required=True)
    with tempfile.TemporaryDirectory() as directory:
        check(p.parse_args(), Path(directory))
