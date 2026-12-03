#!/usr/bin/env python3
"""Prove each original WETH9 receipt declaration over the checked initializer, entry and payment continuation."""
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
        ("Numbers", "N"), ("Maps", "M"), ("Uniform", "U"), ("PaymentReceipts", "PR"), ("ReplyBounds", "B")))
    imports += "import ./transfers.tenet as T\nimport ./transfer_row_model.tenet as P\n"
    imports += "import ./payment_model.tenet as PM\nimport ./withdraw.tenet as V\nimport ./guarded.tenet as G\n"
    imports += "import ./keeps.tenet as KP\nimport ./ledger_bounds.tenet as LB\nimport ./stretch.tenet as H\n"
    laws = (imports + text + "\n" +
            "\n".join(Path(__file__).with_name(f"{group}.tenet.inc").read_text()
                      for group in ("constructor", "getters", "credits", "approval", "transfer-rows", "payment-rows", "chain-rows")))
    dependencies = [Path(__file__).with_name(f"{name}.tenet") for name in (
        "orders", "ledger", "transfers", "transfer_row_model", "payment_model", "ledger_bounds", "keeps", "solvency", "guarded", "stretch", "withdraw")]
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
        (",stipend=2300}", "}", "opening__entry"),
        ("s.balances[ctx.caller]-wad", "s.balances[ctx.caller]+wad", "opening__entry"),
        ("Payment{to=ctx.caller,value=wad", "Payment{to=ctx.caller,value=0", "payment__history"),
        ("Bytes.length(reply.data) > 4096", "Bytes.length(reply.data) > 4095", "after__good"),
        ("Bad{reason} => Reverted{reason}", "Bad{reason} => Reverted{0x}", "relays__raw"),
        ("[W.Withdrawal{ctx.caller,wad}],resumed", "[],resumed", "after__good"),
    ], dependencies, [("ensures.withdraw.open", "raw__open"), ("ensures.withdraw.resume", "raw__resume"),
                      ("WrappedEther.init", "init__holds"), ("WrappedEther.gift", "gift__holds"),
                      ("WrappedEther.step", "step")])
    print("Both kernels checked all 28 WETH9 typed and raw receipts, and the actual initialization, gift and complete execution solvency rules.")


if __name__ == "__main__":
    main()
