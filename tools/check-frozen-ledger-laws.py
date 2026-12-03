#!/usr/bin/env python3
"""Check the meaning of the two frozen mathematical ledger predicates."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
IMPORTS = "import Tenet.Numbers as N\nimport Tenet.Debits as D\nimport Tenet.Surface as A\n"
SUBJECTS = (
    ("weth", "weth", "W.WrappedEther", "solvent",
     "D.LE<A.sum(W.WrappedEther.read.balances(s)),N.U256.num(b)>", "<=", "=="),
    ("erc20", "token", "T.Token", "supply_is_sum",
     "{A.sum(T.Token.read.balances(s)) == N.U256.num(T.Token.read.supply(s)) : N.Num}",
     "U256.num(s.supply)", "U256.num(balance)"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    for subject, filename, state, predicate, meaning, old, new in SUBJECTS:
        frozen = ROOT / "spike/s2/contracts" / subject
        source = (frozen / "LAWS.tenet").read_text().split("\n\n", 2)
        laws = IMPORTS + "\n\n".join(source[:2]) + "\n\n"
        proofs = (f"def read(+s: {state},+b: N.U256,h: {predicate}(s,b)) -> {meaning}: h\n"
                  f"def give(+s: {state},+b: N.U256,h: {meaning}) -> {predicate}(s,b): h\n")
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            env = dict(PATH="/nonexistent", HOME=tmp, TENET_BENDTT=verifier)
            contract = project / (filename + ".tenet")
            shutil.copyfile(frozen / contract.name, contract)
            lawfile = project / "LAWS.tenet"
            lawfile.write_text(laws + proofs)
            book = project / "ledger.bendtt"
            command = [tool, "laws", "--core", contract, "-o", book]
            subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL, check=True)
            subprocess.run([tool, "kernel", "--native", book], cwd=project, env=env, check=True)
            subprocess.run([verifier, book], cwd=project, env=env, check=True)
            previous = book.read_bytes()
            assert laws.count(old) == 1
            lawfile.write_text(laws.replace(old, new) + proofs)
            rejected = subprocess.run(command, cwd=project, env=env, capture_output=True)
            assert rejected.returncode and b"read" in rejected.stderr, rejected.stderr
            assert book.read_bytes() == previous
        print(f"{subject} frozen invariant agrees with the mathematical natural-number predicate.", flush=True)


if __name__ == "__main__":
    main()
