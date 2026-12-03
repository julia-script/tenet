#!/usr/bin/env python3
"""Verify source-scoped scalar receipts and mutations against the uniform entry."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    binary = parser.parse_args().tenet.resolve()
    env = os.environ.copy()
    env.pop("TENET_BEND", None)
    with tempfile.TemporaryDirectory(prefix="tenet-entry-laws-") as sandbox:
        project = Path(sandbox)
        fixture = ROOT / "examples/word-views"
        contract = project / "math.tenet"
        source = (fixture / "math.tenet").read_text()
        contract.write_text(source)
        laws = project / "LAWS.tenet"
        shutil.copyfile(fixture / "RECEIPTS.tenet", laws)
        proof = project / "PROOF.tenet"
        proof.write_text("import Base\nimport ./LAWS.tenet as Laws\n")
        output = project / "checked.bendtt"
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        book = output.read_text()
        for declaration in ("answers", "claims", "checked"):
            assert f"module1_3a_view.{declaration} :" in book
        for method in ("difference", "double"):
            line = next(line for line in book.splitlines() if line.startswith(f"module1_3a_ensures.{method} :"))
            assert "module2_3a_decode" in line and "module2_3a_method" in line
            assert f"module2_3a_Call.{method}" in line
        original_laws = laws.read_text()
        counterexample = project / "counterexample.bendtt"
        def refute(method):
            return subprocess.run([binary, "prove", "--refute", method, proof, "-o", counterexample],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        contract.write_text(source.replace("U256.add_wrap(x, x)", "U256.sub_wrap(x, x)"))
        witness = refute("double")
        assert witness.returncode == 0, witness.stdout
        assert "at calldata 0xeee97206" + f"{1:064x}" in witness.stdout
        assert "actual return 0x" + f"{0:064x}" in witness.stdout
        assert "specified return 0x" + f"{2:064x}" in witness.stdout
        certificate = counterexample.read_text()
        assert "Refuted.counterexample : ∀_v0:(Refuted.statement" in certificate
        assert " -> Empty =" in certificate
        assert "module1_3a_ensures.double :" not in certificate
        subprocess.run([binary, "kernel", counterexample], env=env, check=True)

        # Alter the claimed observation of the actual public call. Both normal
        # kernel checking and refutation should be sensitive to the byte.
        broken = project / "forged.bendtt"
        lines = certificate.splitlines(keepends=True)
        actual = next(i for i, line in enumerate(lines) if line.startswith("Refuted.actual_byte :"))
        lines[actual] = lines[actual].replace(" == (.False,()):Bool}", " == (.True,()):Bool}")
        assert "".join(lines) != certificate
        broken.write_text("".join(lines))
        result = subprocess.run([binary, "kernel", broken], env=env, capture_output=True, text=True)
        assert result.returncode != 0 and "Refuted.actual_byte" in result.stderr + result.stdout

        contract.write_text(source)
        for method, message in (("double", "no counterexample"), ("missing", "unknown entry-scoped law")):
            result = refute(method)
            assert result.returncode != 0 and message in result.stdout, result.stdout
            assert counterexample.read_text() == certificate
        for old, new, file, expected in [
            ("U256.add_wrap(x, x)", "U256.sub_wrap(x, x)", contract, "ensures.double"),
            ("minuend,subtrahend)),[]", "subtrahend,minuend)),[]", laws, "ensures.difference"),
            ("frame.value", "environment.value", laws, "unbound"),
            ("from before,held", "from addend,held", laws, "duplicate"),
            ("U256.add_wrap(addend,addend)", "T.action.double(addend)", laws, "unbound"),
        ]:
            contract.write_text(source)
            laws.write_text(original_laws)
            text = file.read_text()
            if old not in text:
                raise ValueError(f"mutation missed {file.name}")
            file.write_text(text.replace(old, new))
            run = subprocess.run([binary, "prove", "--check-only", proof], env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if run.returncode == 0 or expected not in run.stdout:
                raise ValueError(f"unexpected result for {old}: {run.stdout}")


if __name__ == "__main__":
    main()
