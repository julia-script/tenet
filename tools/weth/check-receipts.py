#!/usr/bin/env python3
"""Check the frozen WETH9 getter, deposit, approval and transfer declarations at their selected raw entries."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_receipts import check

FROZEN = ROOT / "spike/s2/contracts/weth"
METHODS = ("init", "name", "symbol", "decimals", "totalSupply", "balanceOf", "allowance",
           "receive", "fallback", "deposit", "approve", "transfer", "transferFrom")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    text = (FROZEN / "LAWS.tenet").read_text()
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C"),
        ("Numbers", "N"), ("Maps", "M"), ("Uniform", "U")))
    imports += "import ./transfers.tenet as T\nimport ./transfer_row_model.tenet as P\n"
    laws = (imports + text[:text.index("invariant ")] +
            text[text.index("ensures W.WrappedEther.init"):text.index("ensures W.WrappedEther.withdraw")] +
            "\n".join(Path(__file__).with_name(f"{group}.tenet.inc").read_text()
                       for group in ("constructor", "getters", "credits", "approval", "transfer-rows")))
    dependencies = [Path(__file__).with_name(f"{name}.tenet") for name in (
        "orders", "ledger", "transfers", "transfer_row_model", "solvency", "guarded", "stretch", "withdraw")]
    check(tool, FROZEN / "weth.tenet", laws, METHODS, [
        ("Returned{0x,[],empty}", "Returned{Abi.word(balance),[],empty}", "row__init"),
        ('Abi.string("Wrapped Ether")', 'Abi.string("Other")', "name"),
        ("Abi.word(balance)", "Abi.word(U256.zero())", "totalSupply"),
        ("s.allowances[src][guy]", "s.allowances[guy][src]", "allowance"),
        ("s.balances[ctx.caller]+ctx.value", "s.balances[ctx.caller]-ctx.value", "credit"),
        ("set2(ctx.caller,guy,wad)", "set2(guy,ctx.caller,wad)", "approval"),
        ("W.Approval{ctx.caller,guy,wad}", "W.Approval{guy,ctx.caller,wad}", "approval"),
        ("debited[dst]+wad", "s.balances[dst]+wad", "direct"),
        ("src != ctx.caller && limit != U256.max()", "src == ctx.caller && limit != U256.max()", "direct"),
    ], dependencies)
    print("Both kernels checked the thirteen frozen WETH9 constructor, getter, credit, approval and transfer rows and their raw-entry claims.")


if __name__ == "__main__":
    main()
