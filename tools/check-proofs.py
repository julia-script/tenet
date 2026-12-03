#!/usr/bin/env python3
"""Check the Tenet Bend books with the exact frontend and kernel from the design."""

import argparse
import hashlib
import json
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
                        help="also check the expected Tenet verdicts on the source spikes")
    args = parser.parse_args()
    bend = args.bend.resolve()
    revision = subprocess.check_output(["git", "-C", bend, "rev-parse", "HEAD"], text=True).strip()
    if revision != BEND_REVISION:
        parser.error(f"expected Bend {BEND_REVISION}, found {revision}")
    if subprocess.run(["git", "-C", bend, "diff", "--quiet", "HEAD", "--", "bend2"]).returncode:
        parser.error("bend2 has local changes")
    env = os.environ.copy()
    # Verify the released checker before giving the upstream CLI its executable path.
    kernel = subprocess.check_output([args.tenet.resolve() if args.tenet else "tenet", "verifier", "--install"],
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
        with tempfile.TemporaryDirectory(prefix="tenet-standalone-spikes-") as tmp:
            failed |= not standalone(args.tenet.resolve(), bend, kernel, env, Path(tmp), args.require_agreement)
    return int(failed)


def standalone(tenet, bend, kernel, env, temp, strict):
    """Exercise both standalone modes and pass complete positive books to the verifier directly."""
    expected = json.loads((ROOT / "tools/fixtures/standalone-spikes.json").read_text())
    erased = json.loads((ROOT / "tools/fixtures/erased-verdict.json").read_text())
    files = {p.name: p for p in (ROOT / "spike").glob("*.bend")}
    if expected.keys() != files.keys():
        raise ValueError("standalone inventory differs from the six original spikes")
    complete = True
    for name, source in sorted(files.items()):
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected[name]:
            raise ValueError(f"{name} differs from the original source")
        folder = temp / source.stem
        folder.mkdir()
        home = folder / "home"
        home.mkdir()
        native = {"HOME": str(home), "PATH": "/nonexistent", "TENET_BENDTT": "/nonexistent"}
        book = folder / "standalone.bendtt"
        partial = name == "erased.bend"
        goal = OPEN_GOALS.get(name)
        for mode in ("--check-only", "--verdict"):
            cmd = [tenet, "prove", mode, source]
            if mode == "--verdict":
                cmd.extend(["-o", book])
                native["TENET_BENDTT"] = kernel
            result = subprocess.run(cmd, env=native, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if partial:
                if (result.returncode != 1 or "recursive datatype occurs in a function field domain" not in result.stdout
                        or "set TENET_BEND" in result.stdout or book.exists()):
                    raise ValueError(f"standalone erased coverage changed, review the full-source decision: {result.stdout}")
                print(f"standalone {name} {mode}  native source rejected the recursive field domain before kernel checking", flush=True)
            elif goal:
                depth = 8 if name == "dao.bend" else 3
                if (result.returncode != 1 or f"native type check reached {goal} in " not in result.stdout
                        or f"under {depth} binders" not in result.stdout or book.exists()):
                    raise ValueError(f"standalone {name} did not reach its typed open goal: {result.stdout}")
                print(f"standalone {name} {mode}  reached {goal} under {depth} binders", flush=True)
            elif result.returncode or "ALL PROOFS CHECK" not in result.stdout.splitlines():
                raise ValueError(f"standalone {name} {mode}: {result.stdout}")
        if goal:
            continue
        upstream = folder / "upstream.bendtt"
        result = subprocess.run(["bun", bend / "bend2/main.ts", source, "-o", upstream],
                                env=env, capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f"upstream failed to export {source}: {result.stdout}{result.stderr}")
        public = {key.replace("_", "__") for key in
                  re.findall(r"(?m)^(?:def|type|law)\s+([A-Za-z0-9_.]+)", source.read_text())}
        for candidate in ([upstream] if partial else [upstream, book]):
            body = candidate.read_bytes()
            names = set(re.findall(r"(?m)^(?:opaque )?([^\s:]+)\s*:", body.decode()))
            missing = sorted(public - names)
            if partial:
                if missing != sorted(erased["omitted_declarations"]) or hashlib.sha256(body).hexdigest() != erased["export_sha256"]:
                    raise ValueError(f"upstream erased export changed, review omitted declarations: {missing}")
            elif missing:
                raise ValueError(f"{candidate.name} omits original {name} declarations: {missing}")
            direct = subprocess.run([kernel, candidate], env=native, capture_output=True, text=True)
            if direct.returncode or "ALL PROOFS CHECK" not in (direct.stdout + direct.stderr).splitlines():
                raise ValueError(f"released verifier rejected {candidate}: {direct.stdout}{direct.stderr}")
        if partial:
            complete = False
            print(f"standalone {name}  no faithful whole-source verdict; upstream omits {', '.join(missing)}", flush=True)
        else:
            print(f"standalone {name}  both complete exports passed the external verifier ({len(public)} source declarations)", flush=True)
    return complete or not strict


if __name__ == "__main__":
    sys.exit(main())
