#!/usr/bin/env python3
"""Compare build decisions and per-law attribution with the original Bend oracle."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = """import Base
import ./helpers.tenet as H
contract Sample:
  view inspect(x: U256) -> U256:
    H.deployed(x)
"""
# The oracle consumes Bend. This is the elaboration of the single word view
# above. Every other declaration is the same authored source on both paths.
BEND_CONTRACT = """import Base
import ./helpers.tenet as H
def inspect(x: Word(256n)) -> Word(256n): H.deployed(x)
"""
HELPERS = """import Base
@unsafe
def deployed(x: Word(256n)) -> Word(256n): x
def select?(~T: Data,x: T) -> T: x
def body_only?(n: Nat) -> Nat: n
@unsafe
def absent(n: Nat) -> Nat: n
@spec
def restricted(x: Word(256n)) -> Word(256n): x
"""
WRAPPERS = """import Base
import ./helpers.tenet as H
def inner(~seed: Nat,~T: Data,x: T) -> T: H.select(T,x)
def pass_value(~T: Data,x: T) -> T: inner(H.body_only(1n),T,x)
def wrapped(n: Nat) -> Nat: pass_value(Nat,n)
def shadow(absent: Nat) -> Nat: absent
"""
LAWS = """import Base
import ./subject.tenet as V
import ./wrappers.tenet as W
law stated:
  {W.wrapped(1n) == 1n : Nat}
law via_proof:
  {0n == 0n : Nat}
law shadow:
  {W.shadow(1n) == 1n : Nat}
"""
PROOF = """import Base
import ./LAWS.tenet as L
import ./helpers.tenet as H
def witness(n: Nat) -> {0n == 0n : Nat}: {==}
def L.stated(): {==}
def L.via_proof(): witness(H.body_only(1n))
def L.shadow(): {==}
"""


def run(command, directory, env, success=True):
    result = subprocess.run(command, cwd=directory, env=env, text=True, capture_output=True, timeout=120)
    assert (result.returncode == 0) == success, (command, result.stdout, result.stderr)
    return result.stdout + result.stderr


def compare(project, oracle, exe, bend, native, reference, foreign):
    def build(*flags, success=True):
        return run([exe, "build", *flags], project, reference if foreign else native, success)

    def check(mode, success=True):
        return run(["bun", ROOT / "tools/reference/upstream-trust.mjs", bend / "bend2/main.ts", "./module0.bend", mode],
                   oracle, reference, success)

    output = project / "tenet-artifact.json"
    build("--allow-unsafe")
    before = output.read_bytes()
    artifact = json.loads(before)
    files = [Path(unquote(path)).name for path in artifact["sourceUris"]]
    indices = {name: i for i, name in enumerate(files)}

    def stage():
        for i, name in enumerate(files):
            source = (project / name).read_text()
            staged = oracle / f"module{i}.bend"
            Path(str(staged) + ".source").write_text(source)
            if name == "subject.tenet":
                source = BEND_CONTRACT.replace("H.deployed(x)", "H.restricted(x)" if "H.restricted(x)" in source else "H.deployed(x)")
                Path(str(staged) + ".roots").write_text("inspect\n")
            if name == "helpers.tenet":
                Path(str(staged) + ".spec").write_text("restricted\n")
                source = source.replace("@spec\n", "")
            source = re.sub(r"import \./([\w.-]+\.tenet)", lambda m: f"import ./module{indices[m[1]]}.bend", source)
            staged.write_text(source)
        (oracle / "trust-laws.json").write_text(json.dumps(artifact["manifest"]["laws"]))

    stage()
    check("allow")
    report = json.loads((oracle / "trust-report.json").read_text())
    expected = {"deployed": [], "select": ["stated"], "body_only": ["stated", "via_proof"]}
    if foreign:
        expected.update({"oracle": ["effect"], "File": ["handle"]})
    assert {dep["name"]: [law["name"] for law in dep["laws"]] for dep in report} == expected, report
    assert artifact["manifest"]["unsafe"] == report
    for text in (build(success=False), check("strict", False)):
        assert json.loads(re.search(r"requiring --allow-unsafe: (\[.*\])", text)[1]) == report
    assert output.read_bytes() == before
    print(f"{'Bend frontend' if foreign else 'standalone Silk frontend'}: {len(report)} dependencies match under both policies")

    if not foreign:
        contract = project / "subject.tenet"
        contract.write_text(CONTRACT.replace("H.deployed(x)", "H.restricted(x)"))
        stage()
        for flags, mode in [((), "strict"), (("--allow-unsafe",), "allow")]:
            for text in (build(*flags, success=False), check(mode, False)):
                assert "reaches @spec" in text and "inspect" in text and "restricted" in text, text
        contract.write_text(CONTRACT)
        proof = project / "PROOF.tenet"
        proof.write_text(PROOF.replace("def L.shadow(): {==}\n", ""))
        stage()
        for flags, mode in [((), "strict"), (("--allow-unsafe",), "allow")]:
            text = build(*flags, success=False)
            assert "unfilled proof" in text and '"kind":"unfilled law"' in text and '"name":"shadow"' in text, text
            assert "unfilled proof" in check(mode, False)
        assert output.read_bytes() == before


def structured(directory, exe, env, native):
    project = directory / "indicator"
    shutil.copytree(ROOT / "examples/indicator", project)
    proof = project / "PROOF.tenet"
    source = proof.read_text()
    # Both proofs share a typed dispatcher. Mark their distinct arguments
    # so each assumption has exactly one path from an authored law.
    split = "def L.Indicator.step()"
    assert source.count(split) == 1
    source = source.replace(split, "@unsafe\ndef keeps() -> Bool: True{}\n"
                                   "@unsafe\ndef moves() -> Bool: False{}\n" + split)
    for old, new in (("parsed(True{},", "parsed(keeps(),"), ("parsed(False{},", "parsed(moves(),")):
        assert source.count(old) == 1
        source = source.replace(old, new)

    proof.write_text(source)
    strict = run([exe, "build"], project, env, False)
    deps = json.loads(re.search(r"requiring --allow-unsafe: (\[.*\])", strict)[1])
    assert {d["name"]: [law["name"] for law in d["laws"]] for d in deps} == {"keeps": ["dark"], "moves": ["stable"]}, deps
    run([exe, "build", "--allow-unsafe"], project, env)
    assert json.loads((project / "tenet-artifact.json").read_text())["manifest"]["unsafe"] == deps
    vault = directory / "vault"
    shutil.copytree(ROOT / "examples/vault", vault)
    proof = vault / "PROOF.tenet"
    proof.write_text(proof.read_text().replace("def start(", "@unsafe\ndef start("))
    strict = run([exe, "build"], vault, native, False)
    deps = json.loads(re.search(r"requiring --allow-unsafe: (\[.*\])", strict)[1])
    assert {d["name"]: [law["name"] for law in d["laws"]] for d in deps} == {"start": ["owed_is_sum", "solvent"]}, deps
    print("generated invariant and movement proof dependencies attributed to their authored laws")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--bend", type=Path, required=True)
    args = parser.parse_args()
    exe, bend = args.tenet.resolve(), args.bend.resolve()
    native = {k: v for k, v in os.environ.items() if k != "TENET_BEND"}
    native["PATH"] = "/nonexistent"
    reference = dict(os.environ, TENET_BEND=str(bend))
    with tempfile.TemporaryDirectory() as tmp:
        for foreign in (False, True):
            project, oracle = [Path(tmp) / f"{name}-{foreign}" for name in ("project", "oracle")]
            project.mkdir()
            oracle.mkdir()
            sources = {"subject.tenet": CONTRACT, "helpers.tenet": HELPERS, "wrappers.tenet": WRAPPERS,
                       "LAWS.tenet": LAWS, "PROOF.tenet": PROOF}
            if foreign:
                sources["helpers.tenet"] += 'def oracle() -> IO(Unit):\n  import "./unloaded.js"\n'
                sources["LAWS.tenet"] = LAWS.replace("import Base", "import Base\nimport ./helpers.tenet as H")
                sources["LAWS.tenet"] += ("law effect:\n  {H.oracle() == H.oracle() : IO(Unit)}\n"
                                         "law handle:\n  for x: File\n  {0n == 0n : Nat}\n")
                sources["PROOF.tenet"] += "def L.effect(): {==}\ndef L.handle(x): {==}\n"
            for name, body in sources.items():
                (project / name).write_text(body)
            compare(project, oracle, exe, bend, native, reference, foreign)
        structured(Path(tmp), exe, reference, native)


if __name__ == "__main__":
    main()
