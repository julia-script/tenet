"""Check ordinary project functions under the four original helper-using contracts."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    "bit-layout": ("Layouts", 1, "layout.tenet", "layouts.tenet"),
    "templates": ("Mirror", 0, "mirror.tenet", "functions.tenet"),
    "tagged": ("Calculator", 1, "calc.tenet", "effects.tenet"),
    "helpers": ("Arithmetic", 1, "main.tenet", "word_ops.tenet"),
}
# Pin the contract and its imported functions. The original corpus does not
# carry source hashes for separately imported modules.
SOURCE_HASHES = {
    "layout.tenet": "9c15e47126a08b2b484f6ea69cb48d7b992172737b6824716ef127f3ac81b137",
    "layouts.tenet": "daf7b419df82df840bcfdd8c1a33f2899723d1e4f5e98b6a666a3b244d9fb147",
    "mirror.tenet": "52ff8aad82634dba623b30d1e848c02f8a8bf578ac5cf538685e2e7e7bd2af66",
    "functions.tenet": "effbccd64cab905678ac20565a5abba77d68fa555c12a9174b5736041e630eb8",
    "calc.tenet": "58a7b3880fab318cda34cfbf36be6a6cdecb78e8bb7f53a10b66f6ae44330533",
    "effects.tenet": "f74f6315d364302178d531d84e4b20a980e73af2937f415cb053deed843a53c1",
    "main.tenet": "e283b9c43ca3f033cec861d0b26df0190b0c285dc3c5b50b8dad3dec148e7151",
    "word_ops.tenet": "67e2d7aaf5729b73da04f1e5317633e30ffa4eb5fbbe4324cd38a679ea8fc8c3",
}


def source_controls(tenet):
    path = ROOT / "examples/tagged/calc.tenet"
    start = path.read_text()
    old = "      case Ops.Increase{before,delta}: U256.add_wrap(before,delta)"
    controls = [
        ("wrong namespace", "Ops.evaluate(raise,a,b)", "evaluate(raise,a,b)", "unbound contract expression"),
        ("missing arm", old, "", "invalid contract declaration"),
        ("repeated arm", old, old + "\n" + old, "duplicate"),
        ("wrong return type", "Ops.evaluate(raise,a,b)", "Ops.operation(raise,a,b)", "native type check rejected"),
    ]
    offline = os.environ.copy()
    offline.pop("TENET_BEND", None)
    offline["PATH"] = "/nonexistent"
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "effects.tenet").write_bytes((path.parent / "effects.tenet").read_bytes())
        case = root / "calc.tenet"
        case.write_text(start)
        subprocess.run([tenet, "prove", "--check-only", case], check=True, env=offline)
        aliases = start.replace("import ./effects.tenet as Ops",
                                "import ./effects.tenet as Ops\nimport ./effects.tenet as Other")
        case.write_text(aliases.replace("case Ops.Increase{", "case Other.Increase{"))
        subprocess.run([tenet, "prove", "--check-only", case], check=True, env=offline)
        for label, source, new, reason in controls:
            if start.count(source) != 1:
                raise ValueError(f"ambiguous {label} control")
            case.write_text(start.replace(source, new))
            run = subprocess.run([tenet, "prove", "--check-only", case], capture_output=True, text=True, env=offline)
            if run.returncode != 1 or reason not in run.stderr:
                raise ValueError(f"{label} did not fail at the expected checker: {run.stderr}")
        (root / "functions.tenet").write_bytes((ROOT / "examples/templates/functions.tenet").read_bytes())
        case.write_text("import Base\nimport ./functions.tenet as F\ncontract Broken:\n"
                        "  view chosen(flag: Bool) -> Bool: F.repeat(flag,1n)\n")
        run = subprocess.run([tenet, "prove", "--check-only", case], capture_output=True, text=True, env=offline)
        if run.returncode != 1 or "unbound contract expression" not in run.stderr:
            raise ValueError(f"runtime value passed as a static template argument: {run.stderr}")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    source_controls(tenet)
    cases = 0
    for project, (state, fields, filename, imported) in PROJECTS.items():
        directory = ROOT / "examples" / project
        for name in (filename, imported):
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != SOURCE_HASHES[name]:
                raise ValueError(f"changed frozen source in {project}/{name}")
        for cohort in (args.anchors, args.anchors / "generated"):
            index = json.loads((cohort / "index.json").read_text())[project]
            corpus = cohort / (project + ".json.gz")
            raw = gzip.decompress(corpus.read_bytes())
            if hashlib.sha256(raw).hexdigest() != index["sha256"] or len(json.loads(raw)["cases"]) != index["root_cases"]:
                raise ValueError(f"changed frozen receipts in {corpus}")
            subprocess.run([sys.executable, ROOT / "tools/check-uniform-anchors.py", "--tenet", tenet,
                            "--corpus", corpus, "--source", directory / filename, "--state", state,
                            "--fields", str(fields), "--batch-size", "256", "--check-negative"], check=True)
            cases += index["root_cases"]
    print(f"Checked 4 frozen contracts with ordinary source helpers across {cases} original and generated roots.")


if __name__ == "__main__":
    main()
