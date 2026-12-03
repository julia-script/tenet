#!/usr/bin/env python3
"""Check withdrawal stretches and constructive refutations against the reviewed WETH9 source."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FROZEN = "de4f6da300ebf283e84078a1fb0e0fce7918d613caef50a8d7f85cca3e654483"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    original = args.source.read_bytes()
    if hashlib.sha256(original).hexdigest() != FROZEN:
        raise ValueError("expected the reviewed frozen WETH9 contract")
    with tempfile.TemporaryDirectory(prefix="weth-laws-") as folder:
        root = Path(folder)
        source = root / "weth.tenet"
        source.write_bytes(original)
        shutil.copyfile(HERE / "solvency.tenet", root / "solvency.tenet")
        shutil.copyfile(HERE / "withdraw.tenet", root / "withdraw.tenet")
        shutil.copyfile(HERE / "stretch.tenet", root / "stretch.tenet")
        positive = root / "guarded.tenet"
        shutil.copyfile(HERE / positive.name, positive)
        subprocess.run([tenet, "prove", "--verdict", positive], check=True)
        views = root / "views.tenet"
        shutil.copyfile(HERE / views.name, views)
        subprocess.run([tenet, "prove", "--verdict", views], check=True)
        ledger = root / "ledger.tenet"
        shutil.copyfile(HERE / ledger.name, ledger)
        subprocess.run([tenet, "prove", "--verdict", ledger], check=True)
        refuter = root / "refutations.tenet"
        shutil.copyfile(HERE / refuter.name, refuter)
        rejected = subprocess.run([tenet, "prove", "--check-only", refuter], capture_output=True, text=True)
        if rejected.returncode == 0 or "native type check rejected disprove" not in rejected.stderr:
            raise AssertionError(f"the original contract must refute the proposed counterexample: {rejected.stderr}")
        for old, new in [
            (b"Tx.try_send_stipend(who,wad,2300)", b"Tx.try_send(who,wad)"),
            (b"self.balances[who] := U256.sub_wrap(old,wad)", b"self.balances[who] := U256.add_wrap(old,wad)"),
        ]:
            if original.count(old) != 1:
                raise ValueError("the withdrawal mutation site must be unique")
            source.write_bytes(original.replace(old, new))
            subprocess.run([tenet, "prove", "--verdict", refuter], check=True)
    print("Both kernels checked the guarded withdrawal and supply stretches and two refutations of an incorrect Local handoff.")


if __name__ == "__main__":
    main()
