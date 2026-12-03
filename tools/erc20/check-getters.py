#!/usr/bin/env python3
"""Check every frozen Token getter proposition against the actual compiled contract."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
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
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        env = dict(PATH="/nonexistent", HOME=tmp, TENET_BENDTT=independent)
        contract = project / "token.tenet"
        laws = project / "LAWS.tenet"
        shutil.copy(FROZEN / contract.name, contract)
        original = get_laws()
        laws.write_text(original)
        book = project / "open.bendtt"
        command = [tool, "laws", "--core", contract, "-o", book]
        subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL, check=True, timeout=240)
        # Bind every author's proof to both exact statement aliases emitted by
        # the compiler, including the universal raw input and selection premise.
        checked = book.read_text()
        for name in METHODS:
            for goal, proof in (("row", "row"), ("ensures", "raw")):
                statement = f"{goal}.{name}_7e_statement"
                if statement + " :" not in checked:
                    raise ValueError(f"missing frozen claim {statement}")
                checked += f"\nverified__{goal}.{name} : {statement} =\n  {proof}__{name}\n"
        book.write_text(checked)
        for verifier in ([tool, "kernel", book], [independent, book]):
            subprocess.run(verifier, cwd=project, env=env, check=True, timeout=240)
        for old, new, method in [
                ('Abi.string("My Token")', 'Abi.string("Other")', "name"),
                ("Abi.uint8(18)", "Abi.uint8(19)", "decimals"),
                ("s.allowances[src][spender]", "s.allowances[spender][src]", "allowance")]:
            assert original.count(old) == 1
            laws.write_text(original.replace(old, new))
            failure = subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, timeout=240)
            assert failure.returncode and method.encode() in failure.stderr, (method, failure.stderr)
            assert book.read_text() == checked
    print("Both kernels checked all seven frozen Token getter rows and raw-entry claims.")


if __name__ == "__main__":
    main()
