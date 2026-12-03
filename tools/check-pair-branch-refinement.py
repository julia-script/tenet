#!/usr/bin/env python3
"""Check nested transaction choices and the original Pair multiplication limits."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parent
lp = runpy.run_path(str(TOOLS / "check-pair-lp-refinement.py"))
SOL = """pragma solidity =0.5.16;
import './SafeMath.sol';
contract Product {
  uint256 saved;
  event Record(uint256 amount);
  function quote(uint256 a, uint256 b, uint256 flags) external returns (uint256) {
    saved = 3;
    emit Record(saved);
    if (flags != 0) {
      saved = 7;
      if (a == 0) saved = 11; else saved = SafeMath.mul(a,b);
    } else {
      saved = 13;
    }
    if (b == 0) saved += 19;
    emit Record(saved);
    return saved;
  }
}"""


def reference(solc, safe_math, work):
    raw = safe_math.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "4b1c95ff75de7342e0fadff58064820a4eb7c2fcb422a75b4994980ce8e216ae"
    )
    request = {
        "language": "Solidity",
        "sources": {
            "SafeMath.sol": {"content": raw.decode()},
            "Product.sol": {"content": SOL},
        },
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "outputSelection": {"*": {"*": ["evm.deployedBytecode.object"]}},
        },
    }
    with (work / "compiler.json").open("wb") as out:
        subprocess.run(
            [solc, "--standard-json"],
            input=json.dumps(request).encode(),
            stdout=out,
            check=True,
        )
    result = json.loads((work / "compiler.json").read_bytes())
    return bytes.fromhex(
        result["contracts"]["Product.sol"]["Product"]["evm"]["deployedBytecode"][
            "object"
        ]
    )


def invoke(code, args, static=False):
    s = lp["state"]()
    address, owner = lp["PAIR"], lp["USER"]
    s.set_storage(address, 0, 83)
    data = keccak(b"quote(uint256,uint256,uint256)")[:4] + b"".join(
        lp["word"](n) for n in args
    )
    out = s.computation_class.apply_message(
        s,
        Message(4_000_000, address, owner, 0, data, code, is_static=static),
        BaseTransactionContext(0, owner),
    )
    return (
        out.is_error,
        bytes(out.output),
        s.get_storage(address, 0),
        out.get_log_entries(),
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    for key in ("frontend", "tenet", "solc", "safe-math", "source"):
        a.add_argument("--" + key, type=Path, required=True)
    args = a.parse_args()
    tool, frontend = args.tenet.resolve(), args.frontend.resolve()
    raw = args.source.read_text()
    mul = raw[raw.index("def mul<") : raw.index("def quotient<")]
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        src, book, art = (
            work / n for n in ("product.tenet", "product.bendtt", "product.json")
        )
        src.write_text(
            "import Base\n"
            + mul
            + (TOOLS / "fixtures/checked-branch-product.tenet").read_text()
        )
        subprocess.run(
            [frontend, "prove", "--verdict", src, "-o", book],
            cwd=frontend.parents[3],
            check=True,
        )
        official = subprocess.check_output(
            [tool, "verifier", "--install"], text=True
        ).strip()
        subprocess.run([tool, "kernel", book], check=True)
        subprocess.run([official, book], check=True)
        subprocess.run([tool, "lower-book", book, "-o", art], check=True)
        creation, runtime = (
            bytes.fromhex(json.loads(art.read_bytes())[key][2:])
            for key in ("bytecode", "deployedBytecode")
        )
        lp["verify"](tool, book, work, creation, runtime, True)
        oracle = reference(args.solc.resolve(), args.safe_math.resolve(), work)
        maximum = 2**256 - 1
        pairs = [
            (0, 0),
            (0, 8),
            (1, 0),
            (3, 7),
            (maximum, 1),
            (maximum, 0),
            (maximum // 5, 5),
            (maximum // 5 + 1, 5),
            (2**128, 2**128),
            (2**128 - 1, 2**128 + 1),
        ]
        for pair in pairs:
            for flags in (0, 1):
                words = (*pair, flags)
                for static in (False, True):
                    assert invoke(runtime, words, static) == invoke(
                        oracle, words, static
                    ), (words, static)
        # Corrupt only the high byte of the max numerator (PUSH32 all ones).
        bad = bytearray(runtime)
        where = runtime.index(b"\x7f" + b"\xff" * 32)
        bad[where + 1] = 0
        probe = (maximum, 1, 1)
        assert invoke(bytes(bad), probe) != invoke(oracle, probe)
        lp["verify"](
            tool, book, work, creation[: -len(runtime)] + bad, bytes(bad), False
        )
        # Exchange distinct branch-local constants. Concrete storage, return,
        # ordered logs and rollback distinguish the swapped arms.
        for value, words in ((11, (0, 7, 1)), (13, (9, 5, 0))):
            changed = bytearray(runtime)
            marker = bytes((0x60, value))
            pos = changed.index(marker)
            changed[pos + 1] = 41
            assert invoke(bytes(changed), words) != invoke(oracle, words)
            lp["verify"](
                tool,
                book,
                work,
                creation[: -len(runtime)] + changed,
                bytes(changed),
                False,
            )
    print(
        "Forty Cancun paths matched Solidity 0.5.16 and the original Uniswap SafeMath; nested-branch and multiplication changes were refused."
    )


if __name__ == "__main__":
    main()
