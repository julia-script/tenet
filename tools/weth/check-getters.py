#!/usr/bin/env python3
"""Check the original WETH9 getter table over every selected byte input."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_getters import check

FROZEN = ROOT / "spike/s2/contracts/weth"
METHODS = ("name", "symbol", "decimals", "totalSupply", "balanceOf", "allowance")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    text = (FROZEN / "LAWS.tenet").read_text()
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C")))
    laws = (imports + text[:text.index("invariant ")] +
            text[text.index("for view,answer in ["):text.index("for method in [")] +
            Path(__file__).with_name("getters.tenet.inc").read_text())
    check(tool, FROZEN / "weth.tenet", laws, METHODS, [
        ('Abi.string("Wrapped Ether")', 'Abi.string("Other")', "name"),
        ("Abi.word(balance)", "Abi.word(U256.zero())", "totalSupply"),
        ("s.allowances[src][guy]", "s.allowances[guy][src]", "allowance"),
    ])
    print("Both kernels checked the six frozen WETH9 getter rows and their raw-entry claims.")


if __name__ == "__main__":
    main()
