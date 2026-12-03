#!/usr/bin/env python3
"""Check the S1 spike against the pinned Bend exporter and released Lean-built kernel."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SPIKE = Path("spike/certificate")
BEND_REVISION = "6180be5b21c4af6895395b27ad3cde026909364e"


def stage(work):
    # Pinned Bend only accepts imports named .bend. Preserve each module's bytes
    # except for the same import suffix normalization as the Tenet frontend.
    (work / "base").mkdir()
    for source in (ROOT / "base").iterdir():
        if source.suffix in {".bend", ".tenet"}:
            (work / "base" / (source.stem + ".bend")).write_bytes(
                source.read_bytes().replace(b".tenet as", b".bend as"))
    shutil.copytree(ROOT / SPIKE, work / SPIKE)


def verify(work, bend, kernel, native, name):
    output = work / (name + ".bendtt")
    subprocess.run(["bun", bend / "bend2/main.ts", work / SPIKE / (name + ".bend"), "-o", output], check=True)
    start = time.perf_counter()
    result = subprocess.run([kernel, output], check=True, capture_output=True, text=True)
    if result.stdout.strip() != "ALL PROOFS CHECK":
        raise SystemExit(f"{name}: invalid kernel response {result.stdout!r}")
    elapsed = time.perf_counter() - start
    if native:
        subprocess.run([native, "kernel", output], check=True)
    print(json.dumps({"book": name, "lean_kernel_seconds": round(elapsed, 3),
                      "core_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}), flush=True)
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bend", required=True, type=Path)
    parser.add_argument("--tenet", type=Path)
    args = parser.parse_args()
    bend = args.bend.resolve()
    revision = subprocess.check_output(["git", "-C", bend, "rev-parse", "HEAD"], text=True).strip()
    if revision != BEND_REVISION:
        raise SystemExit("unexpected Bend revision")
    subprocess.run(["git", "-C", bend, "diff", "--quiet", "HEAD", "--", "bend2"], check=True)
    kernel = subprocess.check_output(["bun", ROOT / "runtime/verifier.mjs", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory(prefix="tenet-certificate-") as temp:
        work = Path(temp)
        stage(work)
        native = args.tenet.resolve() if args.tenet else None
        for name in ("uniform_checks", "cases", "opcodes"):
            verify(work, bend, kernel, native, name)


if __name__ == "__main__":
    main()
