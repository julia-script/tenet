"""Check the bounded Pair square-root helper against the pinned Uniswap Math library."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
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

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
H = runpy.run_path(str(ROOT.parent / "check-uniform-anchors.py"))
MATH_SHA = "e4a9d451964a0689be2b244322a353de143ca4248d8736d91aca4ffadca4325f"
ADAPTER = """pragma solidity =0.5.16;
import "./Math.sol";
contract Root {
    function root(uint x) external pure returns (uint) { return Math.sqrt(x); }
    function rootProduct(uint x, uint y) external pure returns (uint) {
        uint z = x * y;
        require(y == 0 || z / y == x, "ds-math-mul-overflow");
        return Math.sqrt(z);
    }
}"""


def reference(compiler, library, work):
    raw = library.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MATH_SHA:
        raise ValueError("Uniswap v2-core Math.sol differs from its pinned revision")
    request = {
        "language": "Solidity",
        "sources": {"Math.sol": {"content": raw.decode()}, "Root.sol": {"content": ADAPTER}},
        "settings": {
            "evmVersion": "istanbul",
            "optimizer": {"enabled": True, "runs": 999999},
            "outputSelection": {"*": {"Root": ["evm.deployedBytecode.object"]}},
        },
    }
    with (work / "compiled.json").open("w+") as f:
        subprocess.run(
            [compiler, "--standard-json"], input=json.dumps(request), text=True, stdout=f, check=True
        )
        f.seek(0)
        compiled = json.load(f)
    return bytes.fromhex(compiled["contracts"]["Root.sol"]["Root"]["evm"]["deployedBytecode"]["object"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for label in ("tenet", "source", "solc", "math"):
        p.add_argument("--" + label, type=Path, required=True)
    args = p.parse_args()
    original = args.source.read_text()
    source = original[original.index("def sqrt(") : original.index("contract LiquidityPair:")].removesuffix(
        "@abi(solidity_v1)\n"
    )
    adapters = (
        "contract Root:\n  state:\n    value: U256\n"
        "  view root(x: U256) -> U256: sqrt(x)\n"
        "  entry rootProduct(x: U256,y: U256) -> U256:\n    do Tx<Root,U256>:\n"
        "      result: U256 <- sqrt(mul(x,y))\n      return result\n"
    )
    subject = (
        "import Base\n"
        + original[original.index("def mul<") : original.index("def quotient<")]
        + source
        + adapters
    )
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        src, book = work / "sqrt.tenet", work / "sqrt.bendtt"
        src.write_text(subject)
        native = dict(os.environ, PATH="/nonexistent")
        native.pop("TENET_BEND", None)
        subprocess.run([tool, "prove", "--check-only", src], check=True, env=native)
        H["export_observer"](tool, src, work / "observed.tenet", book)
        code = reference(args.solc.resolve(), args.math, work)
        addr = (0x4242).to_bytes(20, "big")
        owner = (0x1234).to_bytes(20, "big")
        ctx = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
        db = CancunVM.get_state_class()(AtomicDB(), ctx, BLANK_ROOT_HASH)
        db.set_code(addr, code)
        inputs = [
            0,
            1,
            2,
            3,
            4,
            8,
            9,
            10,
            15,
            16,
            17,
            33,
            1000,
            10_000,
            1_000_000,
            1_000_001,
            2**32 - 1,
            10**10,
            2**112 - 1,
        ]
        with book.open("a") as f:
            for i, n in enumerate(inputs + [2**224 - 1, 2**256 - 1]):
                msg = Message(
                    5_000_000, addr, owner, 0, keccak(b"root(uint256)")[:4] + n.to_bytes(32, "big"), code
                )
                out = db.computation_class.apply_message(db, msg, BaseTransactionContext(0, owner))
                value = math.isqrt(n)
                assert not out.is_error and out.output == value.to_bytes(32, "big")
                if i < len(inputs):
                    a, b = (H["word"](x, 256) for x in (n, value))
                    f.write(f"RootCase{i} : {{(sqrt +{a}) == {b} : numbers_3a_U256}} = {{==}}\n")
            # Exercise the general divider independently of the positive Newton denominator.
            mask = 2**256 - 1
            divisors = [
                (0, 0),
                (0, 13),
                (2, 5),
                (5, 5),
                (15, 1),
                (31, 8),
                (2**32 + 3, 19),
                (10**10, 100001),
                (2**112 + 1, 2**64 + 1),
                (mask, mask - 1),
                (mask - 17, mask),
                (mask, 2**255),
                (2**255 + 9, 2**129 + 3),
            ]
            for i, (a, b) in enumerate(divisors):
                word = lambda x: H["word"](x, 256)
                term = H["applications"]("access_3a_div__or", word(a), word(b), word(17))
                f.write(f"DivCase{i} : {{{term} == {word(a//b if b else 17)} : numbers_3a_U256}} = {{==}}\n")
            pool = H["BytePool"]()
            empty = hashlib.sha256(b"{}").hexdigest()
            corpus = {"states": {empty: {}}, "blobs": {}}

            def save(raw):
                key = hashlib.sha256(raw).hexdigest()
                corpus["blobs"][key] = raw.hex()
                return key

            for i, (a, b) in enumerate([(3, 16), (0, 2**256 - 1), (2**255, 2)]):
                data = (
                    keccak(b"rootProduct(uint256,uint256)")[:4]
                    + a.to_bytes(32, "big")
                    + b.to_bytes(32, "big")
                )
                msg = Message(5_000_000, addr, owner, 0, data, code)
                out = db.computation_class.apply_message(db, msg, BaseTransactionContext(0, owner))
                assert out.is_error == (a * b > mask)
                receipt = {
                    "kind": "call",
                    "status": "Revert" if out.is_error else "success",
                    "address": addr.hex(),
                    "sender": owner.hex(),
                    "static": False,
                    "environment": {"block": 1, "timestamp": 0, "chain": 1},
                    "before": empty,
                    "at_entry": empty,
                    "after": empty,
                    "children": [],
                    "logs": [],
                    "data": save(data),
                    "output": save(out.output),
                }
                claim = H["proposition"](corpus, i, receipt, "Root", 1, {}, {}, pool)
                pool.flush(f)
                f.write(claim)
        # kernelFile checks the augmented definitions in Silk, then passes its checked export to pinned bendtt.
        subprocess.run([tool, "kernel", book], check=True)
        for marker in re.finditer(r"\+(?=[a-z])", source):
            at = marker.start()
            src.write_text(subject.replace(source, source[:at] + source[at + 1 :]))
            out = subprocess.run(
                [tool, "prove", "--check-only", src], env=native, text=True, capture_output=True
            )
            assert out.returncode == 1 and "live check rejected bounded.sqrt" in out.stderr
        # Force a second iteration to read the newly assigned value of its first register.
        generic = (
            "import Base\ndef demo(+input: U256) -> U256:\n  +left = input\n  +right = 1\n"
            "  repeat at most 2:\n    if right >= 1000: return left\n"
            "    left = U256.add_wrap(left,right)\n    right = U256.add_wrap(left,1)\n"
            "  return left\ncontract Sequence:\n  state:\n    last: U256\n"
            "  view apply(x: U256) -> U256: demo(x)\n"
        )
        for count, expected in [(2, 11), (1, 5), (0, 4)]:
            src.write_text(generic.replace("at most 2", "at most " + str(count)))
            subprocess.run([tool, "prove", "--verdict", src, "-o", book], check=True)
            with book.open("a") as f:
                f.write(
                    f'SequenceCase : {{(demo +{H["word"](4,256)}) == {H["word"](expected,256)} : numbers_3a_U256}} = {{==}}\n'
                )
            subprocess.run([tool, "kernel", book], check=True)
    print(
        f"Both kernels and the original Solidity library agreed on {len(inputs)} values. The Solidity/Python integer oracle additionally checked two wide boundary cases. Both kernels also checked 13 division and three ABI entry outcomes."
    )


if __name__ == "__main__":
    main()
