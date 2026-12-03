#!/usr/bin/env python3
"""Elaborate the law spikes and replay each complete export with both kernels."""
import argparse
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BOOKS = {
    # The pinned exporter names generic theorem bodies by their template arity.
    "stretch": {"Local", "At", "at.qvvvvvvvvv", "deployed.qvvvvvvvvvvvvv"},
    "deep_observations": {"every.qvvvvvvv", "deployed.qvvvvvvvvvvv"},
    "relational_stretches": {"At", "handed.qvvvvv", "at.qvvvvvvvvv", "deployed.qvvvvvvvvvvvvv"},
    "relational-focus": {"concrete", "catches", "refutes__wrong__start"},
    "deep-observations": {"nested__return", "reject__fake"},
    "guard-projection": {"unpack", "transport"},
    "guard-stretch": {"every", "every__observation", "rejects__temporary__change", "free__does__not__freeze", "no__commit__on__bad"},
    "guarded-pair": {"sound", "observe", "stretch", "executes", "changed", "evil__unprovable"},
    "nested-query": {"rejects__vacuity", "nested"},
    "erc20": {"for__entry", "refuted", "trailing__bytes"},
    "weth": {"proved__withdraw", "proved__view", "trailing__withdraw", "short__withdraw", "whole__call__refuted", "nested__exec", "gift__commits", "gift__view"},
    "pair-queries": {"updates", "public__updates", "public__commits", "trailing__sync", "short__sync", "correct__commits", "wrong__commits", "rejects__duplicate"},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bend", type=Path, required=True)
    parser.add_argument("--tenet", type=Path, required=True)
    args = parser.parse_args()
    bend = args.bend.resolve()
    native = args.tenet.resolve()
    upstream = runpy.run_path(str(ROOT / "tools/check-certificate-spike.py"))
    revision = subprocess.check_output(["git", "-C", bend, "rev-parse", "HEAD"], text=True).strip()
    if revision != upstream["BEND_REVISION"]:
        raise SystemExit("unexpected Bend revision")
    subprocess.run(["git", "-C", bend, "diff", "--quiet", "HEAD", "--", "bend2"], check=True)
    official = subprocess.check_output(["bun", ROOT / "runtime/verifier.mjs", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory(prefix="tenet-laws-") as directory:
        stage = Path(directory)
        upstream["stage"](stage)
        laws = stage / "spike/laws"
        shutil.copytree(ROOT / "spike/laws", laws)
        for name, roots in BOOKS.items():
            source = (stage / "base" if name in {"stretch", "deep_observations", "relational_stretches"} else laws) / (name + ".bend")
            book = stage / (name + ".bendtt")
            result = subprocess.run(["bun", bend / "bend2/main.ts", source, "-o", book],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if result.returncode or "out of scope" in result.stdout:
                raise SystemExit(result.stdout)
            declarations = set(re.findall(r"^([^\s]+) :", book.read_text(), re.MULTILINE))
            if missing := roots - declarations:
                raise SystemExit(f"{name} omitted proof declarations {sorted(missing)}")
            for checker in ([official, book], [native, "kernel", book]):
                result = subprocess.run(checker, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True)
                if result.returncode or "ALL PROOFS CHECK" not in result.stdout.splitlines():
                    raise SystemExit(f"{name} failed in {checker[0]}\n{result.stdout}")
            print(f"{name} passed both kernels ({book.stat().st_size} bytes)", flush=True)


if __name__ == "__main__":
    main()
