#!/usr/bin/env python3
"""Prove each original WETH9 receipt declaration over the checked initializer, entry and payment continuation."""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from frozen_receipts import check

FROZEN = ROOT / "spike/s2/contracts/weth"
METHODS = ("init", "name", "symbol", "decimals", "totalSupply", "balanceOf", "allowance",
           "receive", "fallback", "deposit", "approve", "transfer", "transferFrom")


def sources():
    imports = "".join(f"import Tenet.{module} as {alias}\n" for module, alias in (
        ("TerminalReceipts", "R"), ("Runtime", "RT"), ("Frame", "F"), ("Chain", "C"),
        ("Numbers", "N"), ("Maps", "M"), ("Uniform", "U"), ("PaymentReceipts", "PR"), ("ReplyBounds", "B")))
    imports += "import ./transfers.tenet as T\nimport ./transfer_row_model.tenet as P\n"
    imports += "import ./payment_model.tenet as PM\nimport ./withdraw.tenet as V\nimport ./guarded.tenet as G\n"
    imports += "import ./keeps.tenet as KP\nimport ./ledger_bounds.tenet as LB\nimport ./stretch.tenet as H\n"
    proofs = "\n".join(Path(__file__).with_name(f"{group}.tenet.inc").read_text()
                      for group in ("constructor", "getters", "credits", "approval", "transfer-rows", "payment-rows", "chain-rows"))
    dependencies = [Path(__file__).with_name(f"{name}.tenet") for name in (
        "orders", "ledger", "transfers", "transfer_row_model", "payment_model", "ledger_bounds", "keeps", "solvency", "guarded", "stretch", "withdraw")]
    return imports, proofs, dependencies


def stage_project(directory, imports, proofs, dependencies):
    directory.mkdir(parents=True, exist_ok=True)
    for source in [FROZEN / "weth.tenet", FROZEN / "LAWS.tenet", *dependencies]:
        shutil.copyfile(source, directory / source.name)
    proofs = re.sub(r"(?<![\w.])(answer|history)\.", r"L.\1.", proofs)
    header = "import Base\nimport ./weth.tenet as W\nimport ./LAWS.tenet as L\nimport Tenet.Stretch as Z\n"
    params = {"balanceOf": "src", "allowance": "src,guy", "fallback": "data", "approve": "guy,wad",
              "transfer": "dst,wad", "transferFrom": "src,dst,wad"}
    links = []
    for method in METHODS:
        args = params.get(method, "")
        links.append(f"def L.row.{method}({args}): row_{method}({args})")
    links.extend((
        "def L.ensures.withdraw.open(wad): raw_open(wad)",
        "def L.ensures.withdraw.resume(wad): raw_resume(wad)",
        "def L.WrappedEther.init(): init_holds()",
        "def L.WrappedEther.gift(): gift_holds()",
        "def L.WrappedEther.step(): step()",
    ))
    deployment = Path(__file__).with_name("deployed.tenet.inc").read_text()
    (directory / "PROOF.tenet").write_text(header + imports + proofs + "\n" + "\n".join(links) + "\n" + deployment)


def verify_project(tool, imports, proofs, dependencies):
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary)
        stage_project(project, imports, proofs, dependencies)
        env = {"HOME": temporary, "PATH": "/nonexistent", "TENET_BENDTT": independent}
        verdict = [tool, "prove", "--verdict", "PROOF.tenet", "-o", "whole.bendtt"]
        subprocess.run(verdict, cwd=project, env=env, check=True, timeout=900)
        book = (project / "whole.bendtt").read_bytes()
        assert b"_3a_execution.stretches :" in book and b"_3a_execution.observations :" in book
        assert b"_3a_receipts.policies :" in book and b"_3a_receipts.local :" in book
        path = project / "LAWS.tenet"
        law = path.read_text()
        proof = project / "PROOF.tenet"
        witnessed = proof.read_text()
        for target, source, before, after in (
            (proof, witnessed, "def L.receipts.local(): deployed_local()", "def unrelated() -> Unit: Unit{}"),
            (path, law, "Payment{to=ctx.caller,value=wad", "Payment{to=ctx.caller,value=0"),
            (path, law, "[W.Withdrawal{ctx.caller,wad}],resumed", "[],resumed"),
        ):
            assert source.count(before) == 1
            target.write_text(source.replace(before, after))
            failed = subprocess.run(verdict, cwd=project, env=env, capture_output=True, timeout=240)
            assert failed.returncode and b"SOME PROOFS FAIL" in failed.stderr + failed.stdout, failed.stderr
            assert (project / "whole.bendtt").read_bytes() == book
            target.write_text(source)
    print("Both kernels verified deployed WETH9 stretches and solvency. The missing witness and two changed payment laws were rejected.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tenet", type=Path, help="Check each frozen receipt and its source mutations")
    mode.add_argument("--deployed", type=Path, metavar="TENET", help="Verify the complete project and its negative controls")
    mode.add_argument("--project", type=Path, help="Write the frozen contract, laws and authored PROOF.tenet into this directory")
    config = parser.parse_args()
    imports, proofs, dependencies = sources()
    if config.deployed:
        verify_project(config.deployed.resolve(), imports, proofs, dependencies)
        return
    if config.project:
        stage_project(config.project, imports, proofs, dependencies)
        return
    tool = config.tenet.resolve()
    laws = imports + (FROZEN / "LAWS.tenet").read_text() + "\n" + proofs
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
