#!/usr/bin/env python3
"""Check the frozen WETH9 getter, deposit and approval declarations at their selected raw entries."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_receipts import check

FROZEN = ROOT / "spike/s2/contracts/weth"
METHODS = ("name", "symbol", "decimals", "totalSupply", "balanceOf", "allowance",
           "receive", "fallback", "deposit", "approve")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    text = (FROZEN / "LAWS.tenet").read_text()
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C"),
        ("Numbers", "N"), ("Maps", "M"), ("Uniform", "U")))
    laws = (imports + text[:text.index("invariant ")] +
            text[text.index("for view,answer in ["):text.index("for method,src in [")] +
            "\n".join(Path(__file__).with_name(f"{group}.tenet.inc").read_text()
                       for group in ("getters", "credits", "approval")))
    check(tool, FROZEN / "weth.tenet", laws, METHODS, [
        ('Abi.string("Wrapped Ether")', 'Abi.string("Other")', "name"),
        ("Abi.word(balance)", "Abi.word(U256.zero())", "totalSupply"),
        ("s.allowances[src][guy]", "s.allowances[guy][src]", "allowance"),
        ("s.balances[ctx.caller]+ctx.value", "s.balances[ctx.caller]-ctx.value", "credit"),
        ("set2(ctx.caller,guy,wad)", "set2(guy,ctx.caller,wad)", "approval"),
        ("W.Approval{ctx.caller,guy,wad}", "W.Approval{guy,ctx.caller,wad}", "approval"),
    ])
    print("Both kernels checked the ten frozen WETH9 getter, credit and approval rows and their raw-entry claims.")


if __name__ == "__main__":
    main()
