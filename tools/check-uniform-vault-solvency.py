"""Refute the generated Vault.step of the pay-first mutation with both kernels."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tools/fixtures/uniform-vault-solvency"


def declarations(path):
    """Read the native exporter's blank-line-delimited complete declarations."""
    result = {}
    for declaration in path.read_text().strip().split("\n\n"):
        header, separator, _ = declaration.partition(" : ")
        name = header.removeprefix("opaque ")
        if not separator or not name or name in result:
            raise ValueError(f"invalid declaration in {path.name}")
        result[name] = declaration
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--bendtt", required=True, type=Path)
    args = parser.parse_args()
    tenet, bendtt = args.tenet.resolve(), args.bendtt.resolve()
    vault = ROOT / "examples/vault"
    original = (vault / "vault.tenet").read_text()
    lines = original.splitlines(keepends=True)
    debit, = (i for i, row in enumerate(lines) if "self.deposits[who] := U256.sub" in row)
    send, = (i for i, row in enumerate(lines) if "Tx.send(who, amount)" in row)
    assert debit < send
    lines.insert(debit, lines.pop(send))
    with tempfile.TemporaryDirectory(prefix="tenet-vault-refutation-") as tmp:
        d = Path(tmp)
        env = dict(os.environ, TENET_BENDTT=str(bendtt))
        env.pop("TENET_BEND", None)
        offline = dict(env, HOME=tmp, PATH="/nonexistent")
        source, witness = d / "vault.tenet", d / "WITNESS.tenet"
        source.write_text("".join(lines))
        shutil.copyfile(vault / "LAWS.tenet", d / "LAWS.tenet")
        shutil.copyfile(vault / "refutation_support.tenet", witness)
        claims, proof, complete = (d / name for name in ("claims.bendtt", "witness.bendtt", "refutation.bendtt"))
        # Tenet exports the open obligation as a type. Neither input book
        # contains a proof of the false step.
        subprocess.run([tenet, "laws", "--core", source, "-o", claims], env=offline,
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([tenet, "prove", "--verdict", witness, "-o", proof], env=env, check=True)
        generated, lemmas = declarations(claims), declarations(proof)
        if "Vault.step_7e_statement" not in generated or "Vault.step" in generated:
            raise ValueError("expected the type of the generated and unfilled step")
        for name in generated.keys() & lemmas.keys():
            if generated[name] != lemmas[name]:
                raise ValueError(f"the two exports disagree on {name}")
        complete.write_text("\n\n".join((generated | lemmas).values()) + "\n\n" +
                            (FIXTURE / "specialize.bendtt").read_text())
        subprocess.run([tenet, "kernel", "--native", complete], env=offline, check=True)
        subprocess.run([bendtt, complete], env=offline, check=True)
        for companion in ("REFUTE.tenet", "refutation_support.tenet"):
            shutil.copyfile(vault / companion, d / companion)
        ordinary = d / "PROOF.tenet"
        shutil.copyfile(vault / "UNIFORM_PROOF.tenet", ordinary)

        def diagnostic(mode, expected):
            result = subprocess.run([tenet, "prove", mode, ordinary], env=env if mode == "--verdict" else offline,
                                    capture_output=True, text=True)
            if result.returncode != 1:
                raise ValueError(f"expected the wrong proof to fail: {result.stderr}")
            found = "withdraw breaks invariant solvent at the call out" in result.stderr
            if found != expected:
                raise ValueError(f"wrong counterexample disposition: {result.stderr}")
            return result.stderr

        for mode in ("--check-only", "--verdict"):
            report = diagnostic(mode, True)
            claim_line = next(i for i, line in enumerate(ordinary.read_text().splitlines(), 1)
                              if line.startswith("def Laws.Vault.step("))
            for text in (f"{source}:{debit + 1}:", f"{ordinary}:{claim_line}, Laws.Vault.step, case withdraw",
                         "need  U256.LE(s.owed, U256.sub(balance, amount))",
                         "solvent : U256.LE(s.owed, balance)", "can : U256.LE(amount, balance)"):
                if text not in report:
                    raise ValueError(f"missing diagnostic {text!r}: {report}")
        witness_source = (d / "REFUTE.tenet").read_text()
        (d / "REFUTE.tenet").write_text(witness_source.replace("at withdraw on solvent", "at deposit on solvent"))
        diagnostic("--check-only", False)
        (d / "REFUTE.tenet").write_text(witness_source.replace("W.incoming(),{==},{==},W.contradiction",
                                                                "W.incoming(),{==},{==},Unit{}"))
        diagnostic("--check-only", False)
        (d / "REFUTE.tenet").write_text(witness_source)
        source.write_text(original)
        # A malformed proof on the safe source still gives no certified call fault.
        proof_source = ordinary.read_text()
        original_body = "gift(s,b,g,fit,h)"
        if proof_source.count(original_body) != 1:
            raise ValueError("vault gift proof changed")
        ordinary.write_text(proof_source.replace(original_body, "Unit{}"))
        diagnostic("--check-only", False)
        safe = subprocess.run([tenet, "prove", "--check-only", witness], env=offline,
                              capture_output=True, text=True)
        if safe.returncode != 1 or "native type check rejected at__entry" not in safe.stderr:
            raise ValueError(f"expected the restored write to defeat this refutation: {safe.stderr}")
    print("Both kernels refuted the generated Vault.step at owed = balance = amount = 1.")


if __name__ == "__main__":
    main()
