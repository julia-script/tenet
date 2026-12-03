#!/usr/bin/env python3
"""Release-build the original structured projects and replay their frozen Cancun outcomes."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

from execution_manifest import verify_executions
from refinement_anchors import read, replay

ROOT = Path(__file__).resolve().parents[1]
CAP = runpy.run_path(str(ROOT / "tools/check-guard-refinement.py"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tool, anchors = args.tenet.resolve(), args.anchors.resolve()
    kernel = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        for name, filename in (("guarded-init", "cap.tenet"), ("indicator", "indicator.tenet"), ("vault", "vault.tenet"), ("register", "register.tenet"), ("constructor", "main.tenet"), ("transient", "scratch.tenet")):
            src = ROOT / "examples" / name
            project = Path(tmp) / name
            project.mkdir()
            for file in (filename, "LAWS.tenet"):
                shutil.copyfile(src / file, project / file)
            shutil.copyfile(src / "PROOF.tenet", project / "PROOF.tenet")
            env = {"HOME": tmp, "PATH": "/nonexistent", "TENET_BENDTT": kernel}
            native_env = dict(env, TENET_BENDTT="/nonexistent/verifier", TENET_BEND="/nonexistent/frontend")
            subprocess.run([tool, "build"], cwd=project, env=native_env, check=True, timeout=300)
            native = json.loads((project / "tenet-artifact.json").read_bytes())
            assert native["manifest"]["kernels"] == ["silk"]
            subprocess.run([tool, "build", "--release", "-o", "release.json"],
                           cwd=project, env=env, check=True, timeout=300)
            artifact = json.loads((project / "release.json").read_bytes())
            for key in ("bytecode", "deployedBytecode", "sourceMap", "deployedSourceMap", "abi", "storageLayout"):
                assert native[key] == artifact[key], (name, key)
            if name == "transient":
                assert native["transientStorageLayout"] == artifact["transientStorageLayout"]
                for bank, field in (("storageLayout", "saved"), ("transientStorageLayout", "scratch")):
                    assert artifact[bank]["storage"] == [{"label": field, "slot": "0", "offset": 0, "type": "t_uint256"}]
            manifest = artifact["manifest"]
            assert manifest["backend"] == "checked-book"
            assert manifest["kernels"] == ["silk", "lean-bendtt"] and manifest["unsafe"] == []
            assert manifest["lawsFileSha256"] == hashlib.sha256((src / "LAWS.tenet").read_bytes()).hexdigest()
            book = project / "project.bendtt"
            subprocess.run([tool, "prove", "--verdict", "PROOF.tenet", "-o", book],
                           cwd=project, env=env, check=True, timeout=300)
            invariant_laws = {"transient": [], "constructor": [], "register": [], "indicator": ["dark"], "guarded-init": ["bounded"], "vault": ["solvent", "owed__is__sum"]}
            transition_laws = {"transient": ["restores__scratch"], "constructor": [], "register": [], "indicator": ["stable"], "guarded-init": [], "vault": ["only__you__withdraw", "pays__its__caller"]}
            expected = {"execution.observations": ("observations", invariant_laws[name])}
            if name == "register":
                expected["execution.stretches"] = ("receipts", ["ensures." + method for method in ("advance", "credit", "current", "last")])
            if name == "transient":
                expected["execution.stretches"] = ("receipts", ["ensures.remember", "ensures.current"])
            if name == "constructor":
                expected["execution.stretches"] = ("receipts", ["ensures.read"])
            for transition in transition_laws[name]:
                expected["execution.stretches." + transition] = ("transitions", [transition])
            verify_executions(artifact, book.read_bytes(), [(project / uri).read_bytes() for uri in artifact["sourceUris"]], expected,
                              receipt_table="terminal.checked" if name in {"register", "constructor", "transient"} else "view.checked")
            images = [bytes.fromhex(artifact[field][2:]) for field in ("bytecode", "deployedBytecode")]
            if name == "guarded-init":
                cohorts = CAP["cap_cohorts"](anchors)
                constructor = next(item for item in artifact["abi"] if item["type"] == "constructor")
                assert constructor["stateMutability"] == "payable"
                assert constructor["inputs"] == [{"name": n, "type": "uint256"} for n in ("requested", "max")]
            else:
                cohorts = [read(name, d / (name + ".json.gz")) for d in (anchors, anchors / "generated")]
            if name == "vault":
                assert any("child" in premise and "gas" in premise.lower() for premise in manifest["assumptions"])
            for cohort in cohorts:
                differences = replay(name, cohort, *images, nested=name == "vault")
                if differences:
                    raise AssertionError((name, differences[:3]))
            if name == "register":
                saved = (project / filename).read_text()
                expected_image = (project / "release.json").read_bytes()
                for before, after in [
                    ("self.previous := old", "self.previous := self.value"),
                    ("payment: U256 <- Tx.value()", "payment: U256 <- self.previous"),
                    ("    self.previous\n", "    self.value\n"),
                ]:
                    assert before in saved
                    (project / filename).write_text(saved.replace(before, after))
                    result = subprocess.run([tool, "build", "-o", "release.json"], cwd=project,
                                            env=native_env, capture_output=True, text=True, timeout=180)
                    assert result.returncode != 0 and "native type check rejected" in result.stderr, result
                    assert (project / "release.json").read_bytes() == expected_image
                (project / filename).write_text(saved)
                printed = subprocess.check_output([tool, "laws", "--core", filename], cwd=project, env=native_env)
                assert printed.count(b"\nobligation LAWS.tenet::ensures.") == 4
            print(f"{name}: release artifact matched {sum(len(c['cases']) for c in cohorts)} frozen frames")


if __name__ == "__main__":
    main()
