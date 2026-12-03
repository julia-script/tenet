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


def result_view_reference(cohort):
    # The original suite deploys both compilers with budget 31. Include those
    # independent Solidity frames in the same candidate replacement replay.
    deployed = "3da39504c18e4c4ad817825ac06dcc8affe86f2b7fbf4ce1604d37134a0939e2"
    init = "2d5e994bf5977604447a2c442c406cd210a12c6de409e62629dcd41969633cee"
    creations = [case for case in cohort["cases"] if case["kind"] == "create" and case["output"] == deployed]
    if not creations:
        return ()
    assert len(creations) == 1
    funded = bytes.fromhex(cohort["blobs"][creations[0]["code"]])
    assert funded[-32:] == (31).to_bytes(32, "big") and hashlib.sha256(funded[:-32]).hexdigest() == init
    cohort["blobs"][init] = funded[:-32].hex()
    return [(init, deployed)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tool, anchors = args.tenet.resolve(), args.anchors.resolve()
    kernel = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        for name, filename in (("guarded-init", "cap.tenet"), ("indicator", "indicator.tenet"), ("vault", "vault.tenet"), ("register", "register.tenet"), ("constructor", "main.tenet"), ("transient", "scratch.tenet"), ("result-view", "limits.tenet")):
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
            invariant_laws = {"result-view": [], "transient": [], "constructor": [], "register": [], "indicator": ["dark"], "guarded-init": ["bounded"], "vault": ["solvent", "owed__is__sum"]}
            transition_laws = {"result-view": [], "transient": ["restores__scratch"], "constructor": [], "register": [], "indicator": ["stable"], "guarded-init": [], "vault": ["only__you__withdraw", "pays__its__caller"]}
            expected = {"execution.observations": ("observations", invariant_laws[name])}
            if name == "register":
                expected["execution.stretches"] = ("receipts", ["ensures." + method for method in ("advance", "credit", "current", "last")])
            if name == "transient":
                expected["execution.stretches"] = ("receipts", ["ensures.remember", "ensures.current"])
            if name == "result-view":
                expected["execution.stretches"] = ("receipts", ["ensures.remaining"])
            if name == "constructor":
                expected["execution.stretches"] = ("receipts", ["ensures.read"])
            for transition in transition_laws[name]:
                expected["execution.stretches." + transition] = ("transitions", [transition])
            verify_executions(artifact, book.read_bytes(), [(project / uri).read_bytes() for uri in artifact["sourceUris"]], expected,
                              receipt_table="terminal.checked" if name in {"register", "constructor", "transient", "result-view"} else "view.checked")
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
                references = result_view_reference(cohort) if name == "result-view" else ()
                differences = replay(name, cohort, *images, references=references, nested=name == "vault")
                if differences:
                    raise AssertionError((name, differences[:3]))
            if name == "result-view":
                laws = project / "LAWS.tenet"
                original = laws.read_text()
                guarded_view = original[original.index("ensures V.Limits.remaining"):]
                imports = original[:original.index("ensures V.Limits.init")]
                # A view-only table with no attributed constructor must still
                # validate the custom error name, arity and both U256 operands.
                laws.write_text(imports + guarded_view)
                inspected = subprocess.check_output([tool, "laws", "--core", filename], cwd=project, env=native_env)
                assert b"::ensures.remaining" in inspected and b"::ensures.init" not in inspected
                for invalid in ("Missing{n,s.budget}", "Exceeds{n}", "Exceeds{n,s.unknown}"):
                    laws.write_text(imports + guarded_view.replace("Exceeds{n,s.budget}", invalid))
                    rejected = subprocess.run([tool, "laws", "--core", filename], cwd=project, env=native_env,
                                              capture_output=True)
                    assert rejected.returncode == 1 and "ensures.remaining" not in rejected.stdout.decode()
                laws.write_text(original)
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
