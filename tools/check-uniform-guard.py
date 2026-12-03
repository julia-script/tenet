#!/usr/bin/env python3
"""Check a source guard with transient storage, visible handoffs, and adverse edits."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from execution_manifest import verify_executions

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        shutil.copytree(ROOT / "tools/fixtures/uniform-guard", project, dirs_exist_ok=True)
        env = {"PATH": "/nonexistent", "HOME": tmp, "TENET_BENDTT": independent}

        def cli(*args, ok=True):
            result = subprocess.run([tool, *args], cwd=project, env=env, capture_output=True, timeout=180)
            if (result.returncode == 0) != ok:
                raise AssertionError((args, result.stdout, result.stderr))
            return result.stdout + result.stderr

        book = project / "project.bendtt"
        cli("prove", "--verdict", "PROOF.tenet", "-o", book)
        roots = {line.split(" :", 1)[0] for line in book.read_text().splitlines() if " :" in line}
        assert {"module1_3a_execution.observations", "module1_3a_execution.stretches.frozen",
                "transient__change__refuted", "unlocked__does__not__freeze", "physical__and__lock"} <= roots
        saved = book.read_bytes()
        mutations = [
            ("LAWS", "preserve (s.reserve)", "preserve (s.scratch)"),
            ("LAWS", "preserve (s.reserve)", "preserve (s.unknown)"),
            ("LAWS", "preserve (s.reserve)", "preserve (s.reserve,s.reserve)"),
            ("LAWS", "while active require resumed.held == 1", "while active require resumed.held == 0"),
            ("PROOF", "G.Fields{o(),o()},Some{o()}", "G.Fields{o(),z()},Some{o()}"),
            ("PROOF", "def L.Cell.guards.frozen():", "def discarded_guard():"),
        ]
        for module, old, new in mutations:
            source = project / (module + ".tenet")
            text = source.read_text()
            assert text.count(old) == 1
            source.write_text(text.replace(old, new))
            assert b"SOME PROOFS FAIL" in cli("prove", "--verdict", "PROOF.tenet", "-o", book, ok=False)
            assert book.read_bytes() == saved
            source.write_text(text)

        # The checked-book backend supports persistent scalar fields as well.
        # A physical transient deployment is independently gated by its TSTORE translation.
        state = project / "cell.tenet"
        state.write_text(state.read_text().replace("  transient:\n", ""))
        proof = project / "PROOF.tenet"
        proof.write_text(proof.read_text().split("def other_transient", 1)[0]
                         .replace("G.Projection<G.Fields<N.U256,N.U256>,N.U256>", "G.Projection<Unit,N.U256>"))
        cli("build", "--release", "-o", "persistent.json")
        cli("prove", "--verdict", "PROOF.tenet", "-o", book)
        artifact = json.loads((project / "persistent.json").read_bytes())
        verify_executions(artifact, book.read_bytes(), [(project / uri).read_bytes() for uri in artifact["sourceUris"]], {
            "execution.observations": ("observations", []),
            "execution.stretches.frozen": ("guard", ["frozen"]),
        })
    print("Both kernels checked the guarded contract, visible handoff refutation, physical slots and six refusals.")


if __name__ == "__main__":
    main()
