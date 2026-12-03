#!/usr/bin/env python3
"""Check the concrete vault handoff against the step statement emitted from its laws."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def blocks(text):
    result = {}
    for block in text.strip().split("\n\n"):
        name, separator, _ = block.partition(" : ")
        if not separator:
            raise ValueError(f"malformed core declaration {name[:80]}")
        name = name.removeprefix("opaque ")
        if name in result:
            raise ValueError(f"duplicate declaration {name}")
        result[name] = block
    return result


def bind_obligation(book, report):
    declarations = blocks(book)
    paragraphs, reached = report.split("# Reached definitions\n")
    inspected = blocks(reached)
    header = "obligation LAWS.tenet::Vault.step [Vault.step] : "
    statement, dependencies = next(part.splitlines() for part in paragraphs.split("\n\n")
                                   if part.startswith(header))
    missing = {}
    for name in dependencies.removeprefix("depends on ").split():
        if name in declarations:
            # Use the inspected contract's actual kernel definition for this name.
            declarations[name] = inspected[name]
        else:
            missing[name] = inspected[name]

    # Inspection lists definitions in declaration order, which permits forward
    # references. Emit the additional law definitions after their dependencies.
    active = set()

    def add(name):
        if name in declarations:
            return
        if name in active:
            raise ValueError(f"cyclic law dependency {name}")
        active.add(name)
        term = missing[name].split(" : ", 1)[1]
        for ref in re.findall(r"(?<![\w.])[A-Za-z_][\w.]*", term):
            if ref in missing and ref != name:
                add(ref)
        active.remove(name)
        declarations[name] = missing[name]

    for name in missing:
        add(name)
    for root in ("refuted", "instantiate", "incoming", "initial__solvent", "funded"):
        if root not in declarations:
            raise ValueError(f"required witness omitted: {root}")
    if {"StatementFromLaw", "SameStep"} & declarations.keys():
        raise ValueError("duplicate obligation binding")
    declarations["StatementFromLaw"] = "StatementFromLaw : *(.Q1) =\n  " + statement.removeprefix(header)
    declarations["SameStep"] = "SameStep : {Step == StatementFromLaw : *(.Q1)} =\n  {==}"
    return "\n\n".join(declarations.values()) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    args = parser.parse_args()
    exe = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        source = project / "vault.tenet"
        original = (ROOT / "examples/vault/vault.tenet").read_text()
        shutil.copyfile(ROOT / "examples/vault/LAWS.tenet", project / "LAWS.tenet")
        witness = project / "REFUTE.tenet"
        shutil.copyfile(ROOT / "tools/fixtures/vault-solvency/REFUTE.tenet", witness)
        body = original.splitlines(keepends=True)
        debit, = (i for i, line in enumerate(body) if "self.deposits[who] := U256.sub" in line)
        send, = (i for i, line in enumerate(body) if "Tx.send(who, amount)" in line)
        assert send > debit
        body.insert(debit, body.pop(send))
        source.write_text("".join(body))

        def inspect():
            return subprocess.check_output([exe, "laws", "--core", source], text=True)

        mutated = inspect()
        proof = project / "refutation.bendtt"
        subprocess.run([exe, "prove", "--verdict", witness, "-o", proof], check=True)
        linked = project / "bound.bendtt"
        linked.write_text(bind_obligation(proof.read_text(), mutated))
        subprocess.run([exe, "kernel", linked], check=True)
        # Changing the callee's actual step back to the solvent handoff must
        # invalidate the refutation. Merely failing the old positive proof
        # would give no evidence about which obligation was false.
        source.write_text(original)
        rejected = subprocess.run([exe, "prove", "--check-only", witness], text=True, capture_output=True)
        if rejected.returncode == 0 or "refuted" not in rejected.stderr:
            raise SystemExit(f"incorrect control verdict: {rejected.stderr[:800]}")
        print("Vault.step: owed=1, balance=1, amount=1, successful debit leaves 0 ETH; "
              "the unchanged debt at the payment boundary violates solvent.")


if __name__ == "__main__":
    main()
