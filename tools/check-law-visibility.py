#!/usr/bin/env python3
"""Check the source inventory, kernel statements, and adversarial structured law binders."""
import argparse
import difflib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "tools/fixtures/law-visibility"


def run(exe, *args, success=True, offline=False):
    env = os.environ.copy()
    if offline:
        env.pop("TENET_BEND", None)
        env["PATH"] = "/nonexistent"
    outcome = subprocess.run([exe, *args], env=env, capture_output=True, text=True)
    if (outcome.returncode == 0) != success:
        raise AssertionError(f"{args}: {outcome.returncode}\n{outcome.stderr}")
    return outcome.stdout if success else outcome.stderr


def snapshot(file, text):
    expected = file.read_text()
    if expected != text:
        diff = difflib.unified_diff(expected.splitlines(), text.splitlines(), fromfile=str(file), tofile="actual")
        raise AssertionError("\n".join(line[:250] for line in diff))


def check(exe):
    for name, main in (("vault", "vault"), ("indicator", "indicator"), ("guarded-init", "cap")):
        source = ROOT / "examples" / name / (main + ".tenet")
        snapshot(SNAPSHOTS / (name + ".source"), run(exe, "laws", source, offline=True))
        snapshot(SNAPSHOTS / (name + ".core"), run(exe, "laws", "--core", source, offline=True))

    with tempfile.TemporaryDirectory() as scratch:
        project = Path(scratch) / "project"
        shutil.copytree(ROOT / "examples/vault", project)
        vault = project / "vault.tenet"
        laws = project / "LAWS.tenet"
        original = laws.read_text()
        book = project / "claims.bendtt"
        run(exe, "laws", "--core", vault, "-o", book, offline=True)
        checked = book.read_text()
        assert "Vault.step_7e_statement : *(.Q1)" in checked and "\nVault.step : " not in checked
        run(exe, "kernel", "--native", book, offline=True)
        book.write_text(checked + "\nuse_claim : ∀h:Vault.step_7e_statement -> Vault.step_7e_statement = λh => h\n")
        run(exe, "kernel", "--native", book, offline=True)
        book.write_text(checked + "\nforge_claim : Vault.step_7e_statement = Vault.step\n")
        run(exe, "kernel", "--native", book, success=False, offline=True)
        # A law with a closed static argument has no proof body to specialize.
        laws.write_text(original + "\nlaw same_value:\n  for ~value: Nat\n  {value == value : Nat}\n")
        run(exe, "laws", "--core", vault, "-o", book, offline=True)
        declarations = book.read_text()
        assert "same__value_7e_statement : " in declarations and "\nsame__value : " not in declarations
        run(exe, "kernel", "--native", book, offline=True)
        # Keep the original proof intact. A bare U256 universal can never become the ETH balance.
        laws.write_text(original.replace("for balance: U256", "for x: U256")
                        .replace("s.owed, balance", "s.owed, x"))
        for args in (("laws", "--core", vault), ("build", project / "PROOF.tenet", "-o", project / "bad.json")):
            error = run(exe, *args, success=False, offline=True)
            assert "LAWS.tenet" in error and not (project / "bad.json").exists()

        # A spelling change to the state variable preserves the exact kernel term.
        laws.write_text(original.replace("for s:", "for owed:").replace("s.owed", "owed.owed")
                        .replace("s.deposits", "owed.deposits"))
        (project / "PROOF.tenet").unlink()
        snapshot(SNAPSHOTS / "vault.core", run(exe, "laws", "--core", vault, offline=True))

        # A namespace cannot be rebound as a parameter, even if its name matches a state field.
        laws.write_text(original.replace("for s: V.Vault", "for V: V.Vault").replace("s.owed", "V.owed"))
        assert "LAWS.tenet" in run(exe, "laws", "--core", vault, success=False)
        laws.write_text(original.replace("import ./vault.tenet as V",
                            "import ./vault.tenet as V\nimport ./helper.tenet as V"))
        (project / "helper.tenet").write_text("import Base\n")
        assert "LAWS.tenet" in run(exe, "laws", "--core", vault, success=False)

        # Both a field and the imported helper are named 'owed'. The kernel
        # statement references its resolved module and the helper's own dependency.
        (project / "leaf.tenet").write_text("import Base\ndef zero() -> Word(256n): Word.zero(256n)\n")
        (project / "helper.tenet").write_text(
            "import Base\nimport ./leaf.tenet as Leaf\ndef owed() -> Word(256n): Leaf.zero()\n")
        laws.write_text(original.replace("import ./vault.tenet as V",
                            "import ./vault.tenet as V\nimport ./helper.tenet as Helper")
                        .replace("U256.LE(s.owed, balance)", "U256.LE(s.owed, Helper.owed())"))
        core = run(exe, "laws", "--core", vault, offline=True)
        assert "# module2 = helper.tenet" in core and "# module3 = leaf.tenet" in core
        predicate = core.split("\nsolvent : ", 1)[1].split("\n\n", 1)[0]
        assert "module1_3a_Vault.read.owed" in predicate and "module2_3a_owed" in predicate
        dependencies = core.split("obligation LAWS.tenet::Vault.gift ", 1)[1].split("\n\n", 1)[0]
        assert "module2_3a_owed" in dependencies and "module3_3a_zero" in dependencies

        # A local rebind to a word cannot use its outer state's field accessor.
        laws.write_text(original.replace("invariant solvent:",
                            "def shadow(s: V.Vault, n: U256) -> U256:\n  +s = n\n  s.owed\n\ninvariant solvent:")
                        .replace("U256.LE(s.owed, balance)", "U256.LE(shadow(s,balance), balance)"))
        run(exe, "laws", "--core", vault, success=False)
        laws.write_text(original.replace("import ./vault.tenet as V",
                            "import ./vault.tenet as V\nimport ./helper.tenet as Helper"))
        # A late import can expose all these kinds without an obligation mentioning them.
        leaf = project / "leaf.tenet"
        with leaf.open("a") as out:
            out.write("error Missing{n: U256}\nevent Moved{n: U256}\nrecord Item{balance: U256}\n"
                      "interface Counter:\n  view read() -> U256\n"
                      "@unsafe\ndef promise() -> Bool: True{}\n")
        inventory = run(exe, "laws", vault, offline=True)
        for declaration in ("error Missing", "event Moved", "record Item", "interface Counter", "view read()",
                            "@unsafe\ndef promise", "def owed()", "def zero()"):
            assert declaration in inventory, declaration
        assert inventory.count("def zero()") == 1

    print("Three source and kernel snapshots and adversarial law cases passed.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tenet", type=Path, default=ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet")
    check(cli.parse_args().tenet.resolve())
