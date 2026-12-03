"""Collect read-only observation logs from an instrumented baseline; compare every emitted artifact."""

import argparse
import concurrent.futures
import os
from pathlib import Path
import subprocess
import tempfile


def capture(item):
    name, tree, output, reference = item
    (binary,) = (tree / "build").glob("*/dev/tenet")
    proof = tree / "examples" / name / "PROOF.tenet"
    out = output / (name + ".json")
    with tempfile.TemporaryDirectory() as tmp, (output / (name + ".log")).open("wb") as log:
        subprocess.run(
            [binary, "build", proof, "-o", out],
            cwd=tree,
            env={**os.environ, "TMPDIR": tmp},
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    if out.read_bytes() != (reference / out.name).read_bytes():
        raise ValueError(f"{name}: observer changed emitted artifact")
    return name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("project", nargs="*")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    projects = args.project or sorted(path.stem for path in args.reference.glob("*.json"))
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        work = [
            pool.submit(
                capture, (name, args.checkout.resolve(), args.output.resolve(), args.reference.resolve())
            )
            for name in projects
        ]
        for task in concurrent.futures.as_completed(work):
            print(task.result(), flush=True)
