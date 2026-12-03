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

        register = ROOT / "examples/register"
        for src in register.glob("*.tenet"):
            shutil.copyfile(src, project / src.name)
        subject = project / "register.tenet"
        original = subject.read_text()
        for method, old, new, expected in [
            ("advance", "self.previous := old", "self.previous := self.value",
             ("storage field module", ".read.previous", f"actual field 0x{1:064x}", f"specified field 0x{0:064x}")),
            ("credit", "U256.add_wrap(self.value, payment)", "U256.add_wrap(self.value, self.previous)",
             ("writable, value 0x01", ".read.value", f"actual field 0x{0:064x}", f"specified field 0x{1:064x}")),
            ("last", "    self.previous\n", "    self.value\n",
             ("initial U256 fields (in declaration order) 0x0100", f"actual return 0x{1:064x}", f"specified return 0x{0:064x}")),
            ("credit", "payable entry credit", "entry credit",
             ("writable, value 0x01", "actual revert 0x", "specified return 0x")),
        ]:
            assert original.count(old) == 1
            subject.write_text(original.replace(old, new))
            witness = refute(method)
            assert witness.returncode == 0, witness.stdout
            for fragment in expected:
                assert fragment in witness.stdout, witness.stdout
            certificate = counterexample.read_text()
            for declaration in ("Refuted.statement :", "Refuted.initial_state :", "Refuted.actual_observation :",
                                "Refuted.specified_observation :", "Refuted.counterexample :"):
                assert declaration in certificate
            subprocess.run([binary, "kernel", counterexample], env=env, check=True)
        lines = certificate.splitlines(keepends=True)
        index = next(i for i, line in enumerate(lines) if line.startswith("Refuted.actual_observation :"))
        lines[index] = lines[index].replace(" == (.False,()):Bool}", " == (.True,()):Bool}")
        assert "".join(lines) != certificate
        broken.write_text("".join(lines))
        forged = subprocess.run([binary, "kernel", broken], env=env, capture_output=True, text=True)
        assert forged.returncode != 0 and "Refuted.actual_observation" in forged.stderr + forged.stdout
        subject.write_text(original)
        honest = refute("advance")
        assert honest.returncode != 0 and "no counterexample" in honest.stdout, honest.stdout
        assert counterexample.read_text() == certificate

        fixture = ROOT / "examples/constructor"
        for src in fixture.glob("*.tenet"):
            shutil.copyfile(src, project / src.name)
        subject = project / "main.tenet"
        source = subject.read_text()
        positive = proof.read_text() + """
def receipt(+a: N.U256,+b: N.U256) ->
  T.Created(V.Seed,V.InitArgs,V.empty_state(),V.init,V.init_decode,V.InitArgs.Build{a,b},L.answer.init(a,b)):
  L.ensures.init(a,b)
"""
        proof.write_text(positive)
        subprocess.run([binary, "prove", "--verdict", proof, "-o", output], env=env, check=True)
        valid = output.read_bytes()
        proof.write_text(positive.replace("V.empty_state(),V.init,V.init_decode", "V.empty_state(),RT.init(V.Seed),V.init_decode"))
        rejected = subprocess.run([binary, "prove", "--check-only", proof, "-o", output], env=env, capture_output=True, text=True)
        assert rejected.returncode != 0 and "native type check rejected receipt" in rejected.stderr, rejected
        assert output.read_bytes() == valid
        proof.write_text(positive)
        subject.write_text(source.replace("      self.second := end\n", ""))
        result = refute("init")
        assert result.returncode == 0, result.stdout
        for expected in (f"at calldata 0x{1:064x}{0:064x}\n", "Seed.read.second", f"actual field 0x{1:064x}", f"specified field 0x{0:064x}"):
            assert expected in result.stdout, result.stdout
        evidence = counterexample.read_bytes()
        assert b"observed__init" in evidence and b"terminal__receipts_3a_Created" in evidence
        subprocess.run([binary, "kernel", counterexample], env=env, check=True)
        subject.write_text(source)
        result = refute("init")
        assert result.returncode != 0 and "no counterexample" in result.stdout
        assert counterexample.read_bytes() == evidence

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
