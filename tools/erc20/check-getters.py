#!/usr/bin/env python3
"""Check the frozen Token constructor and every getter against the actual compiled contract."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_receipts import check

FROZEN = ROOT / "spike/s2/contracts/erc20"
METHODS = ("init", "name", "symbol", "decimals", "owner", "totalSupply", "balanceOf", "allowance")


def get_laws():
    text = (FROZEN / "LAWS.tenet").read_text()
    # Keep the constructor, the declared case group and every getter row verbatim.
    header = text[:text.index("invariant ")]
    constructor = text[text.index("ensures T.Token.init()"):text.index("# Any nonpayable method")]
    start = text.index("cases nonpayable(ctx):")
    nonpayable = text[start:text.index("cases writing(ctx):", start)]
    views = text[text.index("for view,answer in ["):]
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C"), ("Uniform", "U"), ("Numbers", "N")))
    proofs = "\n".join(Path(__file__).with_name(name + ".tenet.inc").read_text() for name in ("constructor", "getters"))
    return imports + header + constructor + nonpayable + "\n" + views + "\n" + proofs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    check(tool, FROZEN / "token.tenet", get_laws(), METHODS, [
        ("empty.with(admin=ctx.caller)", "empty", "init__row"),
        ('Abi.string("My Token")', 'Abi.string("Other")', "name"),
        ("Abi.uint8(18)", "Abi.uint8(19)", "decimals"),
        ("s.allowances[src][spender]", "s.allowances[spender][src]", "allowance"),
    ])
    print("Both kernels checked the frozen Token constructor and all seven getters for every selected raw input.")


if __name__ == "__main__":
    main()
