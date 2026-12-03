#!/usr/bin/env python3
"""Check the Lender deployment, its lock, its settlement and three source counterexamples."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from refinement_anchors import read, replay

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    tool = args.parse_args().tenet.resolve()
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        for name in ("lender", "receipt_laws", "settlement", "lock_law", "lock_policy", "LAWS", "PROOF"):
            shutil.copy(ROOT / "examples/flash-loan" / f"{name}.tenet", project)
        shutil.copy(ROOT / "tools/fixtures/unpaid-loan/REFUTE.tenet", project / "unpaid.tenet")
        shutil.copy(ROOT / "tools/fixtures/unlocked-loan/REFUTE.tenet", project / "unlocked.tenet")
        book = project / "checked.bendtt"
        env = {"PATH": "/nonexistent", "HOME": tmp, "TENET_BENDTT": independent}

        def verify(proof, ok=True):
            result = subprocess.run([tool, "prove", "--verdict", proof, "-o", book],
                                    cwd=project, env=env, capture_output=True, timeout=240)
            if (result.returncode == 0) != ok:
                raise AssertionError((proof, result.stdout, result.stderr))
            if ok:
                assert b"Lean-built BendTT checked book" in result.stdout + result.stderr

        artifact = project / "lender.json"
        published = []
        for flags, kernels in (([], ["silk"]), (["--release"], ["silk", "lean-bendtt"])):
            subprocess.run([tool, "build", *flags, "PROOF.tenet", "-o", artifact], env=env, cwd=project, check=True)
            doc = json.loads(artifact.read_bytes())
            assert doc["manifest"]["kernels"] == kernels
            assert doc["storageLayout"]["storage"] == []
            assert [(entry["label"], entry["slot"], entry["offset"]) for entry in
                    doc["transientStorageLayout"]["storage"]] == [("held", "0", 0)]
            names = [record["name"] for record in doc["manifest"]["executionTheorems"]]
            assert any(name.endswith("execution.observations") for name in names)
            assert any(name.endswith("execution.stretches.held__while__lending") for name in names)
            published.append(tuple(bytes.fromhex(doc[key][2:]) for key in ("bytecode", "deployedBytecode")))
        assert published[0] == published[1]
        release = artifact.read_bytes()
        for label in ("flash-loan.json.gz", "generated/flash-loan.json.gz"):
            frozen = read("flash-loan", ROOT / "tools/fixtures/anchors" / label)
            assert not replay("lender", frozen, *published[1], nested=True)

        verify("PROOF.tenet")
        saved = book.read_bytes()
        required = (b"repaid__or__rejected :", b"held__lock__refuses :", b"committed__balance__covers__loan :",
                    b"checked__settlement :", b"locked__at :", b"execution.observations :",
                    b"execution.stretches.held__while__lending :", b"Lender.guards.held__while__lending :")
        assert all(name in saved for name in required)
        verify("unpaid.tenet", ok=False)
        verify("unlocked.tenet", ok=False)
        assert book.read_bytes() == saved
        source = project / "lender.tenet"
        original = source.read_text()
        check = "U256.LE(before, after) <- Tx.need(U256.check_le(before, after)"
        assert original.count(check) == 1
        source.write_text(original.replace(check, check.replace("before, after", "after, after")))
        refused = subprocess.run([tool, "build", "PROOF.tenet", "-o", artifact], cwd=project, env=env, capture_output=True)
        assert refused.returncode and artifact.read_bytes() == release
        verify("settlement.tenet", ok=False)
        assert book.read_bytes() == saved
        verify("unpaid.tenet")
        negative = book.read_bytes()
        assert b"candidate__result :" in negative and b"refuted :" in negative
        lock = "self.held := U256.one()"
        assert original.count(lock) == 1
        source.write_text(original.replace(lock, "self.held := U256.zero()"))
        verify("PROOF.tenet", ok=False)
        assert book.read_bytes() == negative
        verify("unlocked.tenet")
        assert b"at__handoff :" in book.read_bytes()
        # A reentrant call starts with an active lock. This candidate admits
        # that call, clears the lock at the handoff, and would restore it on return.
        limit = "+zero: U256 <- U256.zero()"
        assert original.count(limit) == 1
        source.write_text(original.replace(limit, "+zero: U256 <- U256.one()")
                          .replace(lock, "self.held := U256.zero()"))
        fragment = (ROOT / "tools/fixtures/early-unlock-loan/refutation.tenet.inc").read_text()
        laws = project / "LAWS.tenet"
        guard = laws.read_text().split("law repaid_or_rejected:", 1)[0]
        # This candidate changes the type of the captured zero-bound witness.
        # Check its original guard independently of the other named statements.
        guard = guard.replace("import ./receipt_laws.tenet as R\n", "")
        laws.write_text(guard + "\n" + fragment)
        subprocess.run([tool, "laws", "--core", source, "-o", book], env=env, cwd=project,
                       stdout=subprocess.DEVNULL, check=True, timeout=240)
        statement = "Lender.guards.held__while__lending_7e_statement"
        claims = book.read_text()
        assert statement + " :" in claims and "refuted :" in claims
        # Make both kernels compare the author's argument with the compiler's
        # own exported premise. The open book contains no assumed law witnesses.
        with book.open("a") as out:
            out.write(f"\nsource_guard_refutation : ∀h:{statement} -> Empty =\n  λh => (refuted h)\n")
        for command in ([tool, "kernel", book], [independent, book]):
            subprocess.run(command, env=env, cwd=project, check=True, timeout=240)
    lender = ROOT / "examples/flash-loan/lender.tenet"
    corpus = ROOT / "tools/fixtures/anchors"
    for cases in (corpus / "flash-loan.json.gz", corpus / "generated/flash-loan.json.gz"):
        subprocess.run([sys.executable, ROOT / "tools/check-uniform-anchors.py", "--tenet", tool,
                        "--source", lender, "--corpus", cases, "--state", "Lender", "--fields", "1",
                        "--scalar", "0:transient:0:256", "--check-negative"], check=True)
    print("Both kernels checked the deployed Lender guard and settlement, and refuted all three source mutations.")


if __name__ == "__main__":
    main()
