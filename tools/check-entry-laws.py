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
        shutil.copyfile(fixture / "LAWS.tenet", laws)
        proof = project / "PROOF.tenet"
        shutil.copyfile(fixture / "PROOF.tenet", proof)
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

        contract.write_text(source.replace("U256.sub_wrap(x, y)", "U256.sub_wrap(y, x)"))
        second = refute("difference")
        assert second.returncode == 0, second.stdout
        assert "actual return 0x" + "ff" * 32 in second.stdout, second.stdout
        assert "specified return 0x" + f"{1:064x}" in second.stdout
        certificate = counterexample.read_text()
        subprocess.run([binary, "kernel", counterexample], env=env, check=True)
        contract.write_text(source)
        for method, message in (("double", "no counterexample"), ("missing", "unknown entry-scoped law")):
            result = refute(method)
            assert result.returncode != 0 and message in result.stdout, result.stdout
            assert counterexample.read_text() == certificate
        # Same parameterized nonpayable group as the frozen ERC-20 LAWS.
        # The compiler must bind each call independently and preserve its
        # place in the ordered cases. A group can also supply multiple rows.
        group = ("cases nonpayable(ctx):\n"
                 "  ctx.value != 0 => Reverted{0x}\n")
        bundled = original_laws.replace("ensures ", group + "\nensures ", 1)
        bundled = bundled.replace("frame.value != 0 => Reverted{0x}", "nonpayable(frame)")
        bundled = bundled.replace("environment.value != 0 => Reverted{0x}", "nonpayable(environment)")
        laws.write_text(bundled)
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        assert output.read_text() == book

        combined = ("cases receipt(c,value,old):\n"
                    "  c.value != 0 => Reverted{0x}\n"
                    "  otherwise => Returned{Abi.word(U256.add_wrap(value,value)),[],old}\n")
        original_double = ("nonpayable(frame)\n"
                           "    otherwise => Returned{Abi.word(U256.add_wrap(addend,addend)),[],before}")
        full = bundled.replace(group, group + combined).replace(original_double, "receipt(frame,addend,before)")
        laws.write_text(full)
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        assert output.read_text() == book
        for wrong in (bundled.replace("nonpayable(frame)", "nonpayable(frame,held)"),
                      bundled.replace("nonpayable(frame)", "missing(frame)"),
                      bundled.replace("nonpayable(frame)", "nonpayable(unknown)"),
                      bundled.replace("ctx.value", "frame.value"),  # capture from the caller
                      bundled.replace(group, group + group),
                      bundled.replace("ctx.value != 0", "ctx.value == 0"),
                      full.replace("receipt(frame,addend,before)", "receipt(frame,addend,before)\n  surplus")):
            laws.write_text(wrong)
            result = subprocess.run([binary, "prove", "--check-only", proof], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert result.returncode != 0, result.stdout
        table = """import Base
import ./math.tenet as T
cases nonpayable(ctx):
  ctx.value != 0 => Reverted{0x}
for view,answer in [
  (T.Math.double(x),Abi.word(U256.add_wrap(x,x))),
  (T.Math.difference(x,y),Abi.word(U256.sub_wrap(x,y)))]:
  ensures view:
    begins Call{ctx}
    from s,balance
    cases:
      nonpayable(ctx)
      otherwise => Returned{answer,[],s}
"""
        laws.write_text(table)
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        assert output.read_text() == book
        for old, new in [
            ("ensures view:", "ensures answer:"),
            ("for view,answer", "for view,view"),
            ("from s,balance", "from answer,balance"),
            ("Math.difference(x,y),Abi.word(U256.sub_wrap(x,y))", "Math.double(x),Abi.word(U256.add_wrap(x,x))"),
            ("(T.Math.difference", "(Unknown.Math.difference"),
            ("U256.sub_wrap(x,y)", "U256.sub_wrap(y,x)"),
            ("Returned{answer", "Returned{undeclared"),
        ]:
            assert table.count(old) == 1
            laws.write_text(table.replace(old, new))
            rejected = subprocess.run([binary, "prove", "--check-only", proof], env=env,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert rejected.returncode == 1, rejected.stdout
        laws.write_text(original_laws)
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

        fixture = ROOT / "tools/fixtures/uniform-execution"
        for name in ("PROOF.tenet", "math.tenet", "LAWS.tenet"):
            shutil.copyfile(fixture / name, project / name)
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        valid_output = output.read_bytes()
        for root in ("observations", "stretches"):
            assert f"module1_3a_execution.{root} :".encode() in valid_output
        client = proof.read_text()
        for old, new in [
            ("== L.Returned{V.empty_state(),RT.bytes(zero(),Nil{})}", "== L.Reverted{Nil{}}"),
            ("{Nil{} == Nil{} :", "{Nil{} == Con{F.Log{Nil{},Nil{}},Nil{}} :"),
            ("raw(),L.Here{}", "raw(),L.AfterLog{L.Here{}}"),
        ]:
            assert client.count(old) == 1
            proof.write_text(client.replace(old, new))
            result = subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if result.returncode != 1 or "native type check rejected checked__result" not in result.stdout:
                raise ValueError(f"wrong whole-execution claim {new!r}: {result.stdout}")
            assert output.read_bytes() == valid_output


if __name__ == "__main__":
    main()
