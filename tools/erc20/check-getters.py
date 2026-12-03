#!/usr/bin/env python3
"""Check every frozen Token getter proposition against the actual compiled contract."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_receipts import check

FROZEN = ROOT / "spike/s2/contracts/erc20"
METHODS = ("name", "symbol", "decimals", "owner", "totalSupply", "balanceOf", "allowance")


def get_laws():
    text = (FROZEN / "LAWS.tenet").read_text()
    # Keep the declared case group and all table rows verbatim. The constructor
    # and the five mutating methods have separate rule bodies.
    header = text[:text.index("invariant ")]
    start = text.index("cases nonpayable(ctx):")
    nonpayable = text[start:text.index("cases writing(ctx):", start)]
    views = text[text.index("for view,answer in ["):]
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C")))
    return imports + header + nonpayable + "\n" + views + "\n" + (ROOT / "tools/erc20/getters.tenet.inc").read_text()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    check(tool, FROZEN / "token.tenet", get_laws(), METHODS, [
        ('Abi.string("My Token")', 'Abi.string("Other")', "name"),
        ("Abi.uint8(18)", "Abi.uint8(19)", "decimals"),
        ("s.allowances[src][spender]", "s.allowances[spender][src]", "allowance"),
    ])
    print("Both kernels checked all seven frozen Token getter rows and raw-entry claims.")


if __name__ == "__main__":
    main()
