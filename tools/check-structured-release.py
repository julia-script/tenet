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
        for name, filename in (("guarded-init", "cap.tenet"), ("indicator", "indicator.tenet"), ("vault", "vault.tenet")):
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
            manifest = artifact["manifest"]
            assert manifest["backend"] == "checked-book"
            assert manifest["kernels"] == ["silk", "lean-bendtt"] and manifest["unsafe"] == []
            assert manifest["lawsFileSha256"] == hashlib.sha256((src / "LAWS.tenet").read_bytes()).hexdigest()
            book = project / "project.bendtt"
            subprocess.run([tool, "prove", "--verdict", "PROOF.tenet", "-o", book],
                           cwd=project, env=env, check=True, timeout=300)
            invariant_laws = {"indicator": ["dark"], "guarded-init": ["bounded"], "vault": ["solvent", "owed__is__sum"]}
            transition_laws = {"indicator": ["stable"], "guarded-init": [], "vault": ["only__you__withdraw", "pays__its__caller"]}
            expected = {"execution.observations": ("observations", invariant_laws[name])}
            for transition in transition_laws[name]:
                expected["execution.stretches." + transition] = ("transitions", [transition])
            verify_executions(artifact, book.read_bytes(), [(project / uri).read_bytes() for uri in artifact["sourceUris"]], expected)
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
            print(f"{name}: release artifact matched {sum(len(c['cases']) for c in cohorts)} frozen frames")


if __name__ == "__main__":
    main()
