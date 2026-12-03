#!/usr/bin/env python3
"""Check the Lender deployment, its lock, its settlement and two source counterexamples."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    tool = args.parse_args().tenet.resolve()
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        for name in ("lender", "receipt_laws", "settlement", "lock_law", "lock_policy", "GUARD_LAWS", "GUARD_PROOF"):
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

        verify("GUARD_PROOF.tenet")
        saved = book.read_bytes()
        required = (b"checked__settlement :", b"locked__at :", b"execution.observations :",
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
        verify("settlement.tenet", ok=False)
        assert book.read_bytes() == saved
        verify("unpaid.tenet")
        negative = book.read_bytes()
        assert b"candidate__result :" in negative and b"refuted :" in negative
        lock = "self.held := U256.one()"
        assert original.count(lock) == 1
        source.write_text(original.replace(lock, "self.held := U256.zero()"))
        verify("GUARD_PROOF.tenet", ok=False)
        assert book.read_bytes() == negative
        verify("unlocked.tenet")
        assert b"at__handoff :" in book.read_bytes()
    lender = ROOT / "examples/flash-loan/lender.tenet"
    corpus = ROOT / "tools/fixtures/anchors"
    for cases in (corpus / "flash-loan.json.gz", corpus / "generated/flash-loan.json.gz"):
        subprocess.run([sys.executable, ROOT / "tools/check-uniform-anchors.py", "--tenet", tool,
                        "--source", lender, "--corpus", cases, "--state", "Lender", "--fields", "1",
                        "--scalar", "0:transient:0:256", "--check-negative"], check=True)
    print("Both kernels checked the deployed Lender guard and settlement, and refuted both source mutations.")


if __name__ == "__main__":
    main()
