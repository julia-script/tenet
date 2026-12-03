#!/usr/bin/env python3
"""Check structured source obligations on actual constructor, gift and entry semantics."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    binary = parser.parse_args().tenet.resolve()
    fixture = Path(__file__).resolve().parent / "fixtures/uniform-structured"
    with tempfile.TemporaryDirectory(prefix="tenet-structured-") as temp:
        case = Path(temp)
        for name in ("contract", "LAWS", "PROOF"):
            shutil.copyfile(fixture / f"{name}.tenet", case / f"{name}.tenet")
        root = case / "PROOF.tenet"

        def check(mode, valid):
            env = os.environ.copy()
            env.pop("TENET_BEND", None)
            if mode == "--check-only":
                env["PATH"] = "/nonexistent"
            result = subprocess.run([binary, "prove", mode, root], env=env, capture_output=True, text=True)
            diagnostic = result.stdout + result.stderr
            if valid:
                if result.returncode or "ALL PROOFS CHECK" not in diagnostic:
                    raise RuntimeError(diagnostic)
            elif result.returncode != 1 or "SOME PROOFS FAIL" not in diagnostic:
                raise RuntimeError(f"expected a native proof rejection: {diagnostic}")

        check("--check-only", True)
        check("--verdict", True)
        mutations = [
            ("contract", "do Tx<Box,Unit>: return Unit{}", "do Tx<Box,Unit>:\n      self.value := 1"),
            ("LAWS", "first.value == last.value", "Word.inc(256n,first.value) == last.value"),
            ("LAWS", "to last: V.Box", "to first: V.Box"),
            ("PROOF", "def L.Box.gift(): s => b => g => fit => h => h", ""),
        ]

        def reject_mutations(mutations):
            for filename, old, new in mutations:
                path = case / f"{filename}.tenet"
                original = path.read_text()
                if original.count(old) != 1:
                    raise ValueError(f"mutation site changed in {filename}")
                path.write_text(original.replace(old, new))
                try:
                    check("--check-only", False)
                except RuntimeError as failure:
                    raise RuntimeError(f"{filename} mutation {old!r}: {failure}") from failure
                path.write_text(original)

        reject_mutations(mutations)
        seed = fixture.parent / "uniform-seed-law"
        shutil.copyfile(fixture.parents[2] / "examples/constructor/main.tenet", case / "contract.tenet")
        for name in ("LAWS.tenet", "PROOF.tenet"):
            shutil.copyfile(seed / name, case / name)
        check("--check-only", True)
        check("--verdict", True)
        reject_mutations([
            ("contract", "      self.mask := 0x" + "f" * 64 + "\n", ""),
            ("contract", "self.second := end", "self.second := start"),
            ("contract", "self.paid := Tx.value()", "self.paid := start"),
            ("PROOF", "V.empty_state(),RT.init(V.Seed))) -> Empty", "V.empty_state(),V.init)) -> Empty"),
        ])
    print("Both kernels accepted Box and Seed proofs. Eight invalid variants were rejected.")


if __name__ == "__main__":
    main()
