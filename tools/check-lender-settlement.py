#!/usr/bin/env python3
"""Check the Lender's real post-send continuation and its unpaid-loan counterexample."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    tool = args.parse_args().tenet.resolve()
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        for name in ("lender", "receipt_laws", "settlement"):
            shutil.copy(ROOT / "examples/flash-loan" / f"{name}.tenet", project)
        shutil.copy(ROOT / "tools/fixtures/unpaid-loan/REFUTE.tenet", project)
        book = project / "checked.bendtt"
        env = {"PATH": "/nonexistent", "HOME": tmp, "TENET_BENDTT": independent}

        def verify(proof, ok=True):
            result = subprocess.run([tool, "prove", "--verdict", proof, "-o", book],
                                    cwd=project, env=env, capture_output=True, timeout=240)
            if (result.returncode == 0) != ok:
                raise AssertionError((proof, result.stdout, result.stderr))
            if ok:
                assert b"Lean-built BendTT checked book" in result.stdout + result.stderr

        verify("settlement.tenet")
        saved = book.read_bytes()
        assert b"checked__settlement :" in saved and b"locked__at :" in saved
        verify("REFUTE.tenet", ok=False)
        assert book.read_bytes() == saved
        source = project / "lender.tenet"
        original = source.read_text()
        check = "U256.LE(before, after) <- Tx.need(U256.check_le(before, after)"
        assert original.count(check) == 1
        source.write_text(original.replace(check, check.replace("before, after", "after, after")))
        verify("settlement.tenet", ok=False)
        assert book.read_bytes() == saved
        verify("REFUTE.tenet")
        negative = book.read_bytes()
        assert b"candidate__result :" in negative and b"refuted :" in negative
    print("Both kernels checked Lender settlement and refuted the unchanged claim on an unpaid loan.")


if __name__ == "__main__":
    main()
