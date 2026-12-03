#!/usr/bin/env python3
"""Check structured source obligations on actual constructor, gift and entry semantics."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def check(binary, root, mode, valid, rejected=None):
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
    elif rejected and f"native type check rejected {rejected}\n" not in diagnostic:
        raise RuntimeError(f"expected rejection at {rejected}: {diagnostic}")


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

        check(binary, root, "--check-only", True)
        check(binary, root, "--verdict", True)
        mutations = [
            ("contract", "do Tx<Box,Unit>: return Unit{}", "do Tx<Box,Unit>:\n      self.value := 1"),
            ("LAWS", "first.value == last.value", "Word.inc(256n,first.value) == last.value"),
            ("LAWS", "to last: V.Box", "to first: V.Box"),
            ("PROOF", "def L.Box.gift(): s => b => g => fit => h => h", ""),
        ]
        for filename, old, new in mutations:
            path = case / f"{filename}.tenet"
            original = path.read_text()
            if original.count(old) != 1:
                raise ValueError(f"mutation site changed in {filename}")
            path.write_text(original.replace(old, new))
            try:
                check(binary, root, "--check-only", False)
            except RuntimeError as failure:
                raise RuntimeError(f"{filename} mutation {old!r}: {failure}") from failure
            path.write_text(original)
    vault = Path(__file__).resolve().parents[1] / "examples/vault/UNIFORM_PROOF.tenet"
    check(binary, vault, "--check-only", True)
    check(binary, vault, "--verdict", True)
    with tempfile.TemporaryDirectory(prefix="tenet-vault-accounting-") as temp:
        case = Path(temp)
        for source in (vault, vault.with_name("LAWS.tenet"), vault.with_name("vault.tenet")):
            shutil.copyfile(source, case / source.name)
        contract = case / "vault.tenet"
        original = contract.read_text()
        writes = "self.deposits[who] := new\n      self.owed          := all"
        swapped = "self.deposits[who] := all\n      self.owed          := new"
        if original.count(writes) != 1:
            raise ValueError("vault deposit writes changed")
        contract.write_text(original.replace(writes, swapped))
        check(binary, case / vault.name, "--check-only", False, rejected="deposited")
    examples = vault.parents[1]
    for subject, contract, filename, original, wrong in [
        ("indicator", "indicator", "indicator", "self.light := U256.zero()", "self.light := 1"),
        ("guarded-init", "cap", "LAWS", "RT.prefix(3136718078,", "RT.prefix(3136718079,"),
    ]:
        source = examples / subject
        root = source / "UNIFORM_PROOF.tenet"
        check(binary, root, "--check-only", True)
        check(binary, root, "--verdict", True)
        with tempfile.TemporaryDirectory(prefix=f"tenet-{subject}-") as temp:
            case = Path(temp)
            for basename in (root.name, "LAWS.tenet", f"{contract}.tenet"):
                shutil.copyfile(source / basename, case / basename)
            path = case / f"{filename}.tenet"
            text = path.read_text()
            if text.count(original) != 1:
                raise ValueError(f"mutation changed in {path.name}")
            path.write_text(text.replace(original, wrong))
            check(binary, case / root.name, "--check-only", False)
    print("Both kernels accepted Indicator and Guarded-init. A changed storage write and a wrong error selector failed.")
    print("Both kernels accepted the original vault proofs. Swapping its deposit writes failed at deposited.")
    print("Both kernels accepted the structured laws; four invalid variants were rejected.")


if __name__ == "__main__":
    main()
