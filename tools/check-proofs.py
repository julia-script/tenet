#!/usr/bin/env python3
"""Check the Tenet Bend books with the exact frontend and kernel from the design."""

import argparse
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BEND_REVISION = "6180be5b21c4af6895395b27ad3cde026909364e"
OPEN_GOALS = {"dao.bend": "?at_the_call", "twice.bend": "?second_payment"}


def stage_libraries(target):
    """Give the upstream checker its required .bend names for Tenet library imports."""
    library = ROOT / "base"
    for source in sorted((*library.glob("*.tenet"), *library.glob("*.bend"))):
        output = target / source.with_suffix(".bend").name
        if output.exists():
            raise ValueError(f"ambiguous library import {output.name}")
        text = re.sub(r"(?m)^(import \./[\w-]+)\.tenet( as )", r"\1.bend\2", source.read_text())
        output.write_text(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bend", required=True, type=Path, help="checkout of bendlang/bend")
    parser.add_argument("--require-agreement", action="store_true",
                        help="run the design's strict checker-agreement gate on the original spikes")
    parser.add_argument("--tenet", type=Path,
                        help="also check Tenet mode agreement and both kernels on the complete erased fixture")
    args = parser.parse_args()
    bend = args.bend.resolve()
    revision = subprocess.check_output(["git", "-C", bend, "rev-parse", "HEAD"], text=True).strip()
    if revision != BEND_REVISION:
        parser.error(f"expected Bend {BEND_REVISION}, found {revision}")
    if subprocess.run(["git", "-C", bend, "diff", "--quiet", "HEAD", "--", "bend2"]).returncode:
        parser.error("bend2 has local changes")
    env = os.environ.copy()
    # Verify the released checker before giving the upstream CLI its executable path.
    kernel = subprocess.check_output(["bun", ROOT / "runtime/verifier.mjs", "--install"],
                                     env=env, text=True).strip()
    env["BENDTT"] = kernel
    env.pop("BEND_DIR", None)
    with tempfile.TemporaryDirectory(prefix="tenet-upstream-books-") as tmp:
        staged = Path(tmp)
        stage_libraries(staged)
        return check_books(args, bend, kernel, env, staged)


def check_books(args, bend, kernel, env, staged):
    failed = False
    books = sorted((ROOT / "spike").glob("*.bend"))
    if not args.require_agreement:
        books.extend(sorted((ROOT / "base").glob("*.bend")))
    for book in books:
        for flag in ("--check-only", "--verdict"):
            result = subprocess.run(
                ["bun", bend / "bend2/main.ts", staged / book.name if book.parent == ROOT / "base" else book, flag], env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
            reason = OPEN_GOALS.get(book.name) if book.parent.name == "spike" else None
            if not args.require_agreement and flag == "--verdict" and book == ROOT / "spike/erased.bend":
                reason = "BendTT: out of scope:\n- cheat:"
            if reason:
                ok = (result.returncode == 1 and "SOME PROOFS FAIL" in result.stdout.splitlines()
                      and reason in result.stdout)
                if book.name == "erased.bend":
                    ok = ok and "- main: a λ that uses a variable twice" in result.stdout
            else:
                ok = result.returncode == 0 and "ALL PROOFS CHECK" in result.stdout.splitlines()
            status = ("rejected as expected" if reason else "accepted") if ok else "UNEXPECTED"
            print(f"{book.relative_to(ROOT)} {flag}  {status}", flush=True)
            if not ok:
                print(result.stdout, file=sys.stderr)
                failed = True
    if args.tenet:
        tenet = args.tenet.resolve()
        env["TENET_BEND"] = str(bend)
        for source in sorted((ROOT / "spike").glob("*.bend")):
            reason = OPEN_GOALS.get(source.name)
            if source.name == "erased.bend":
                reason = "cheat"
            for mode in ("--check-only", "--verdict"):
                result = subprocess.run([tenet, "prove", mode, source], env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                ok = (result.returncode == 1 and reason in result.stdout if reason else
                      result.returncode == 0 and "ALL PROOFS CHECK" in result.stdout.splitlines())
                print(f"tenet {source.name} {mode}  {'passed' if ok else 'UNEXPECTED'}", flush=True)
                if not ok:
                    print(result.stdout, file=sys.stderr)
                    failed = True
        # The upstream exporter omits the duplicated affine lambda in dead code.
        # The complete fixture retains that lambda at its original binder quantity.
        # Invoke the reference binary separately so native rejection cannot mask it.
        fixture = ROOT / "tools/fixtures/erased-complete.bendtt"
        for argv, reason in [([tenet, "kernel", fixture], "native type check rejected cheat"),
                             ([kernel, fixture], "In cheat:")]:
            result = subprocess.run(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            ok = result.returncode == 1 and reason in result.stdout
            print(f"{Path(argv[0]).name} complete erased fixture  {'rejected' if ok else 'UNEXPECTED'}")
            if not ok:
                print(result.stdout, file=sys.stderr)
                failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
