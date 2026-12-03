#!/usr/bin/env python3
"""Check a concrete violation of the native vault entry at its actual payment boundary."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--bendtt", type=Path, required=True)
    args = parser.parse_args()
    tenet, bendtt = args.tenet.resolve(), args.bendtt.resolve()
    original = (ROOT / "examples/vault/vault.tenet").read_text()
    proof = (ROOT / "tools/fixtures/uniform-vault-solvency/refutation.tenet").read_text()
    imports, definitions = proof.split("\ndef one()", 1)

    def subject(contract):
        return imports + "\n" + contract + "\ndef one()" + definitions

    lines = original.splitlines(keepends=True)
    debit, = (i for i, line in enumerate(lines) if "self.deposits[who] := U256.sub" in line)
    send, = (i for i, line in enumerate(lines) if "Tx.send(who, amount)" in line)
    assert debit < send
    lines.insert(debit, lines.pop(send))

    with tempfile.TemporaryDirectory(prefix="tenet-vault-law-") as directory:
        tmp = Path(directory)
        src, book = tmp / "vault.tenet", tmp / "refutation.bendtt"
        env = os.environ.copy()
        env.pop("TENET_BEND", None)
        env.update(PATH="/nonexistent", HOME=directory, TENET_BENDTT=str(bendtt))
        src.write_text(subject("".join(lines)))
        subprocess.run([tenet, "prove", "--check-only", src], env=env, check=True)
        # On branches using the bootstrap verifier installer, it still needs
        # its distribution runtime to invoke the pinned binary on verdict.
        verdict_env = dict(os.environ, TENET_BENDTT=str(bendtt))
        subprocess.run([tenet, "prove", "--verdict", src, "-o", book], env=verdict_env, check=True)
        subprocess.run([bendtt, book], env=env, check=True)
        terms = book.read_text()
        expected = ("observed__entry", "instance", "instantiate", "initial__solvent",
                    "funded", "refuted", "Concrete", "killed")
        for root in expected:
            if "\n" + root + " : " not in terms:
                raise ValueError(f"unverified source declaration {root}")
        src.write_text(subject(original))
        safe = subprocess.run([tenet, "prove", "--check-only", src], env=env, text=True, capture_output=True)
        if not safe.returncode or "native type check rejected refuted" not in safe.stderr:
            raise ValueError(f"incorrect verdict for the restored source: {safe.stderr}")
    print("Both kernels checked the concrete payment-boundary refutation and the entry premises.")


if __name__ == "__main__":
    main()
