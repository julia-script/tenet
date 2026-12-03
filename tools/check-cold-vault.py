#!/usr/bin/env python3
"""Time independent cold, standalone checks of the original vault."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BUDGET_SECONDS = 5.0


def measure(tenet):
    samples = []
    for _ in range(3):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {}
            for variable, folder in (("HOME", "home"), ("TMPDIR", "tmp"), ("PATH", "empty-path")):
                path = root / folder
                path.mkdir()
                env[variable] = str(path)
            # Start the wall clock before spawning. Source staging, elaboration,
            # liveness and type checking are all part of this measurement.
            start = time.monotonic()
            result = subprocess.run([tenet, "prove", "--check-only", "examples/vault/PROOF.tenet"],
                                    cwd=ROOT, env=env, capture_output=True, timeout=3 * BUDGET_SECONDS)
            seconds = time.monotonic() - start
            if result.returncode or result.stdout != b"ALL PROOFS CHECK\n":
                raise RuntimeError((result.stdout + result.stderr).decode(errors="replace"))
            samples.append(seconds)
    median = statistics.median(samples)
    print(json.dumps({"cold_wall_seconds": [round(x, 3) for x in samples], "median_seconds": round(median, 3),
                      "budget_seconds": BUDGET_SECONDS}))
    if median > BUDGET_SECONDS:
        raise SystemExit("cold standalone vault check exceeded its wall-clock budget")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    measure(parser.parse_args().tenet.resolve())
