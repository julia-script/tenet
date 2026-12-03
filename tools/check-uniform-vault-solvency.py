"""Refute the generated Vault.step of the pay-first mutation with both kernels."""
import argparse
import os
import re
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


def reachable(declarations, roots):
    """Keep the complete transitive definitions used by a kernel-level term."""
    tokens = re.compile(r"[A-Za-z_][A-Za-z_0-9.]*")
    needed = set()
    pending = list(roots)
    while pending:
        name = pending.pop()
        if name in needed:
            continue
        needed.add(name)
        pending.extend(token for token in tokens.findall(declarations[name]) if token in declarations and token not in needed)
    return {name: row for name, row in declarations.items() if name in needed}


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
        shutil.copyfile(FIXTURE / "refutation.tenet", witness)
        claims, proof, complete = (d / name for name in ("claims.bendtt", "witness.bendtt", "refutation.bendtt"))
        # Tenet exports the open obligation as a type. Neither input book
        # contains a proof of the false step.
        subprocess.run([tenet, "laws", "--core", source, "-o", claims], env=offline,
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([tenet, "prove", "--verdict", witness, "-o", proof], env=env, check=True)
        generated, lemmas = declarations(claims), declarations(proof)
        if "Vault.step_7e_statement" not in generated or "Vault.step" in generated:
            raise ValueError("expected the type of the generated and unfilled step")
        specialize = (FIXTURE / "specialize.bendtt").read_text()
        tokens = set(re.findall(r"[A-Za-z_][A-Za-z_0-9.]*", specialize))
        generated = reachable(generated, {"Vault.step_7e_statement"})
        lemmas = reachable(lemmas, (tokens & lemmas.keys()) - {"Vault.step_7e_statement"})
        for name in generated.keys() & lemmas.keys():
            if generated[name] != lemmas[name]:
                raise ValueError(f"the two exports disagree on {name}")
        complete.write_text("\n\n".join((generated | lemmas).values()) + "\n\n" +
                            specialize)
        subprocess.run([tenet, "kernel", "--native", complete], env=offline, check=True)
        subprocess.run([bendtt, complete], env=offline, check=True)
        source.write_text(original)
        safe = subprocess.run([tenet, "prove", "--check-only", witness], env=offline,
                              capture_output=True, text=True)
        if safe.returncode != 1 or "native type check rejected at__entry" not in safe.stderr:
            raise ValueError(f"expected the restored write to defeat this refutation: {safe.stderr}")
    print("Both kernels refuted the generated Vault.step at owed = balance = amount = 1.")


if __name__ == "__main__":
    main()
