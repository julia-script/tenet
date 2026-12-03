#!/usr/bin/env python3
"""Build a source project and independently exercise its certified Cancun images."""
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
SCALAR = runpy.run_path(str(ROOT / "tools/check-scalar-refinement.py"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(tool, directory):
    def cli(*args, env=None, ok=True):
        proc = subprocess.run(
            [tool, *args], cwd=directory, env=env, capture_output=True, timeout=180
        )
        output = (proc.stdout + proc.stderr).decode(errors="replace")
        if (proc.returncode == 0) != ok:
            raise AssertionError(f"{args}: {output[-3000:]}")
        return output

    source = directory / "math.tenet"
    original = ROOT / "examples/word-views"
    shutil.copyfile(original / "math.tenet", source)
    shutil.copyfile(original / "LAWS.tenet", directory / "LAWS.tenet")
    proof = directory / "PROOF.tenet"
    # A user can use a similar spelling in a different module. It cannot
    # register a compiler-generated theorem.
    proof.write_text("import Base\nimport ./LAWS.tenet as Laws\ndef execution.observations() -> Unit: Unit{}\n")
    native = {"PATH": "/nonexistent", "HOME": str(directory), "TENET_BENDTT": "/absent"}
    cli("build", "-o", "native.json", env=native)
    verifier = cli("verifier", "--install").strip()
    provisioned = {**native, "TENET_BENDTT": verifier}
    cli("build", "--release", "-o", "release.json", env=provisioned)
    cli("prove", "--verdict", "PROOF.tenet", "-o", "checked.bendtt", env=provisioned)
    cli("lower-book", "checked.bendtt", "-o", "from-book.json", env=native)
    inspection = cli("laws", "--core", "math.tenet", env=native)
    for name in ("ensures.difference", "ensures.double"):
        assert f"obligation LAWS.tenet::{name} " in inspection

    artifact = json.loads((directory / "native.json").read_bytes())
    release = json.loads((directory / "release.json").read_bytes())
    assert artifact["manifest"]["kernels"] == ["silk"]
    assert release["manifest"].pop("kernels") == ["silk", "lean-bendtt"]
    artifact["manifest"].pop("kernels")
    assert artifact == release
    manifest = artifact["manifest"]
    blobs = [(directory / uri).read_bytes() for uri in artifact["sourceUris"]]
    verify_executions(artifact, (directory / "checked.bendtt").read_bytes(), blobs, {
        "execution.observations": ("observations", []),
        "execution.stretches": ("receipts", ["ensures.difference", "ensures.double"]),
    })
    assert manifest["sourcesSha256"] == list(map(digest, blobs))
    assert manifest["lawsFileSha256"] == digest((directory / "LAWS.tenet").read_bytes())
    assert manifest["checkedBookSha256"] == digest((directory / "checked.bendtt").read_bytes())
    assert manifest["refinement"] == "trusted-validator" and manifest["unsafe"] == []
    assert len(manifest["laws"]) == 2
    for law in manifest["laws"]:
        section = blobs[law["module"]][law["start"]:law["end"]]
        assert section.startswith(b"ensures ") and digest(section) == law["sha256"]
    assert [item["name"] for item in artifact["abi"]] == ["difference", "double"]
    assert artifact["storageLayout"]["storage"] == []
    from_book = json.loads((directory / "from-book.json").read_bytes())
    images = []
    for key, name in (("bytecode", "creation"), ("deployedBytecode", "runtime")):
        assert artifact[key] == from_book[key]
        data = bytes.fromhex(artifact[key].removeprefix("0x"))
        assert digest(data) == manifest[name + "Sha256"]
        (directory / (name + ".bin")).write_bytes(data)
        images.append(data)
    anchors = ROOT / "tools/fixtures/anchors"
    for cohort in (anchors, anchors / "generated"):
        frozen = read("word-views", cohort / "word-views.json.gz")
        differences = replay("word-views", frozen, *images)
        assert not differences, (cohort, differences)
    for actual, expected in SCALAR["executions"](*images):
        assert actual == ("Revert" if expected is None else "success", expected or b"", (), 0, 0)
    cli("validate-image", "--book", "checked.bendtt", "creation.bin", "runtime.bin", env=native)
    cli("validate-image", "PROOF.tenet", "creation.bin", "runtime.bin", env=native)
    alternative = SCALAR["independent_image"](reject_one_word=True)
    for name, data in zip(("creation.bin", "runtime.bin"), alternative):
        (directory / name).write_bytes(data)
    cli("validate-image", "PROOF.tenet", "creation.bin", "runtime.bin", env=native, ok=False)

    # Only authored receipts select a method. A same-named auxiliary
    # definition in the law module does not claim the other public entry.
    law_file = directory / "LAWS.tenet"
    full = law_file.read_text()
    law_file.write_text(full.split("ensures T.Math.difference", 1)[0] +
                        "def answer.difference() -> Unit: Unit{}\n")
    cli("build", "-o", "partial.json", env=native)
    partial = json.loads((directory / "partial.json").read_bytes())["manifest"]
    receipt = next(item for item in partial["executionTheorems"] if item["family"] == "receipts")
    assert [law["name"] for law in receipt["laws"]] == ["module1_3a_ensures.double"]
    law_file.write_text(full)

    # A source edit that contradicts the authored receipt must preserve the
    # last published image, even when the caller explicitly permits unsafe code.
    previous = (directory / "native.json").read_bytes()
    saved = source.read_text()
    source.write_text(saved.replace("U256.add_wrap", "U256.sub_wrap"))
    for flags in ((), ("--allow-unsafe",)):
        cli("build", *flags, "-o", "native.json", env=native, ok=False)
        assert (directory / "native.json").read_bytes() == previous
    source.write_text(saved + "  view multiply(x: U256, y: U256) -> U256:\n    U256.mul_wrap(x,y)\n")
    message = cli("build", "-o", "native.json", env=native, ok=False)
    assert f"math.tenet:{saved.count(chr(10)) + 1}: cannot lower checked entry multiply" in message, message
    assert (directory / "native.json").read_bytes() == previous
    source.write_text(saved)
    with proof.open("a") as stream:
        stream.write("law still_open:\n  {False{} == True{} : Bool}\n")
    for flags in ((), ("--allow-unsafe",)):
        cli("build", *flags, "-o", "native.json", env=native, ok=False)
        assert (directory / "native.json").read_bytes() == previous


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        check(tool, Path(tmp))
    print("Source and release manifests, checked-book images, 23 Cancun controls, 31 frozen frames and rejection controls passed")
