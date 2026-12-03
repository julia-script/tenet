#!/usr/bin/env python3
"""Check structured source obligations on actual constructor, gift and entry semantics."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def check(binary, root, mode, valid, rejected=None, roots=()):
    env = os.environ.copy()
    env.pop("TENET_BEND", None)
    if mode == "--check-only":
        env["PATH"] = "/nonexistent"
    with tempfile.TemporaryDirectory(prefix="tenet-checked-theorems-") as output:
        command = [binary, "prove", mode, root]
        book = Path(output) / "checked.bendtt"
        if roots:
            command.extend(["-o", book])
        result = subprocess.run(command, env=env, capture_output=True, text=True)
        if roots and result.returncode == 0:
            names = {line.split(" :", 1)[0] for line in book.read_text().splitlines() if " :" in line}
            for theorem in roots:
                if theorem not in names:
                    raise RuntimeError(f"missing generated theorem {theorem}")
    diagnostic = result.stdout + result.stderr
    if valid:
        if result.returncode or "ALL PROOFS CHECK" not in diagnostic:
            raise RuntimeError(diagnostic)
    elif result.returncode != 1 or "SOME PROOFS FAIL" not in diagnostic:
        raise RuntimeError(f"expected a native proof rejection: {diagnostic}")
    elif rejected and f"native type check rejected {rejected}\n" not in diagnostic:
        raise RuntimeError(f"expected rejection at {rejected}: {diagnostic}")


def vault_observers(binary):
    root = Path(__file__).resolve().parents[1]
    vault = root / "examples/vault"
    with tempfile.TemporaryDirectory(prefix="tenet-vault-observers-") as temp:
        case = Path(temp)
        for filename in ("LAWS.tenet", "vault.tenet"):
            shutil.copyfile(vault / filename, case / filename)
        shutil.copyfile(vault / "UNIFORM_PROOF.tenet", case / "PROOF.tenet")
        client = case / "CLIENT.tenet"
        shutil.copyfile(root / "tools/fixtures/uniform-vault-observers.tenet", client)
        check(binary, client, "--check-only", True)
        check(binary, client, "--verdict", True)
        text = client.read_text()
        assert text.count("L.execution.stretches.pays_its_caller(") == 1
        client.write_text(text.replace("L.execution.stretches.pays_its_caller(", "L.execution.stretches.only_you_withdraw("))
        check(binary, client, "--check-only", False, rejected="every__pays__its__caller")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--vault-observers", action="store_true")
    args = parser.parse_args()
    binary = args.tenet.resolve()
    if args.vault_observers:
        vault_observers(binary)
        return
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
            ("PROOF", "tick_data(),Span.Here{}", "tick_data(),Span.AfterLog{Span.Here{}}"),
            ("PROOF", "V.Box.read.value(V.empty_state()) == zero()", "V.Box.read.value(V.empty_state()) == N.U256.one()"),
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
                    check(binary, root, "--check-only", False)
                except RuntimeError as failure:
                    raise RuntimeError(f"{filename} mutation {old!r}: {failure}") from failure
                path.write_text(original)

        reject_mutations(mutations)
        seed = fixture.parent / "uniform-seed-law"
        shutil.copyfile(fixture.parents[2] / "examples/constructor/main.tenet", case / "contract.tenet")
        for name in ("LAWS.tenet", "PROOF.tenet"):
            shutil.copyfile(seed / name, case / name)
        check(binary, root, "--check-only", True)
        check(binary, root, "--verdict", True)
        reject_mutations([
            ("contract", "      self.mask := 0x" + "f" * 64 + "\n", ""),
            ("contract", "self.second := end", "self.second := start"),
            ("contract", "self.paid := Tx.value()", "self.paid := start"),
            ("PROOF", "V.empty_state(),RT.init(V.Seed))) -> Empty", "V.empty_state(),V.init)) -> Empty"),
            ("PROOF", "D.Original{O.Between{}}", "D.Original{O.AtReturn{}}"),
            ("PROOF", "C.Frame{V.observed_init(V.empty_state(),N.U256.add_wrap(pre,C.pay(e)),e,args)}",
             "C.Frame{U.run(V.Seed,RT.init(V.Seed,args),e,V.empty_state(),N.U256.add_wrap(pre,C.pay(e)))}"),
            ("PROOF", "{V.Seed.read.mask(mid) == Word.not(256n,Word.zero(256n))", "{V.Seed.read.mask(mid) == Word.zero(256n)"),
        ])
    print("Both kernels accepted Box and Seed proofs. Thirteen invalid variants were rejected.")
    vault = Path(__file__).resolve().parents[1] / "examples/vault/UNIFORM_PROOF.tenet"
    check(binary, vault, "--check-only", True)
    check(binary, vault, "--verdict", True, roots=(
        "module1_3a_execution.observations",
        "module1_3a_execution.stretches.only__you__withdraw",
        "module1_3a_execution.stretches.pays__its__caller",
    ))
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


if __name__ == "__main__":
    main()
