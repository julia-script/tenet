#!/usr/bin/env python3
"""Check ordered, typed event receipts against the original Journal program and Cancun observations."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from refinement_anchors import journal, read

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    original = ROOT / "examples/event-history"
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        for name in ("PROOF.tenet", "LAWS.tenet", "journal.tenet"):
            shutil.copy(original / name, project / name)
        env = {"PATH": "/nonexistent", "HOME": tmp, "TENET_BENDTT": verifier}
        laws = project / "LAWS.tenet"
        model = laws.read_text()
        artifact = project / "journal.json"
        published = []
        for flags, kernels in (([], ["silk"]), (["--release"], ["silk", "lean-bendtt"])):
            subprocess.run([tool, "build", *flags, "PROOF.tenet", "-o", artifact], env=env, cwd=project, check=True)
            doc = json.loads(artifact.read_bytes())
            assert doc["manifest"]["kernels"] == kernels
            published.append(tuple(bytes.fromhex(doc[key][2:]) for key in ("bytecode", "deployedBytecode")))
        assert published[0] == published[1]
        for label in ("event-history.json.gz", "generated/event-history.json.gz"):
            cohort = read("event-history", ROOT / "tools/fixtures/anchors" / label)
            assert not journal(cohort, *published[1], nested=True)
        output = project / "receipt.bendtt"
        command = [tool, "prove", "--verdict", "PROOF.tenet", "-o", output]
        subprocess.run(command, env=env, cwd=project, check=True)
        checked = output.read_bytes()
        for claim in (b"log__snapshots :", b"row.record :", b"ensures.record :", b"row.checkpoint :", b"ensures.checkpoint :",
                      b"execution.observations :", b"execution.stretches :"):
            assert claim in checked, claim
        first = "J.Changed{s.value,U256.add_wrap(s.value,delta),delta,s.value,ctx.value}"
        checkpoint = "J.Checkpoint{}"
        sequence = first + ",\n      " + checkpoint
        assert model.count(sequence) == 1
        swapped = model.replace(sequence, checkpoint + ",\n      " + first)
        for wrong in (swapped, model.replace(first, first.replace(",delta,s.value,", ",s.value,delta,")),
                      model.replace(sequence, first)):
            laws.write_text(wrong)
            refused = subprocess.run(command, env=env, cwd=project, capture_output=True)
            assert refused.returncode and b"rejected model" in refused.stdout + refused.stderr, refused
            assert output.read_bytes() == checked

        # The first Changed event has indexed arguments. Checkpoint has none.
        # Tie this distinguishing observation to the exact generated typed row.
        fragment = (ROOT / "tools/fixtures/reordered-events/refutation.tenet.inc").read_text()
        (project / "LAWS.tenet").write_text(swapped + "\n" + fragment)
        negative = project / "refutation.bendtt"
        subprocess.run([tool, "laws", "--core", "journal.tenet", "-o", negative], cwd=project, env=env,
                       stdout=subprocess.DEVNULL, check=True)
        assert "row.record_7e_statement :" in negative.read_text()
        with negative.open("a") as out:
            out.write("\nrefuted_generated : ∀h:row.record_7e_statement -> Empty =\n  λh => (refuted h)\n")
        for kernel in ([tool, "kernel", negative], [verifier, negative]):
            subprocess.run(kernel, env=env, cwd=project, check=True)
    for cohort in ("event-history.json.gz", "generated/event-history.json.gz"):
        subprocess.run([sys.executable, ROOT / "tools/check-uniform-anchors.py", "--tenet", tool,
                        "--source", original / "journal.tenet", "--corpus", ROOT / "tools/fixtures/anchors" / cohort,
                        "--state", "Journal", "--fields", "1", "--scalar", "0:slot:0:256", "--check-negative"], check=True)
    print("Verified Journal's exact ordered events, state, indexed arguments, and reordered-law refutation.")


if __name__ == "__main__":
    main()
