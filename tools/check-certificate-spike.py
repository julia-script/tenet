#!/usr/bin/env python3
"""Check the S1 spike against the pinned Bend exporter and released Lean-built kernel."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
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


def verify(work, bend, kernel, native, name, writes=0):
    output = work / (name + ".bendtt")
    subprocess.run(["bun", bend / "bend2/main.ts", work / SPIKE / (name + ".bend"), "-o", output], check=True)
    start = time.perf_counter()
    result = subprocess.run([kernel, output], check=True, capture_output=True, text=True)
    if result.stdout.strip() != "ALL PROOFS CHECK":
        raise SystemExit(f"{name}: invalid kernel response {result.stdout!r}")
    elapsed = time.perf_counter() - start
    if native:
        subprocess.run([native, "kernel", output], check=True)
    report = {"book": name, "lean_kernel_seconds": round(elapsed, 3),
              "core_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}
    if writes:
        report.update(whole_slot_writes=writes, lean_seconds_per_write=round(elapsed / writes, 3))
    print(json.dumps(report), flush=True)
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
    installer = args.tenet.resolve() if args.tenet else shutil.which("tenet")
    if installer is None:
        parser.error("pass --tenet or put tenet on PATH to resolve the pinned verifier")
    kernel = subprocess.check_output([installer, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory(prefix="tenet-certificate-") as temp:
        work = Path(temp)
        stage(work)
        native = args.tenet.resolve() if args.tenet else None
        for name in ("uniform_checks", "constructor_cases", "dynamic_cases", "vault_cases", "opcodes", "refinement_checks", "projection_checks"):
            verify(work, bend, kernel, native, name)
        sys.path.insert(0, str(ROOT / SPIKE))
        from generate import generate, raw
        from lowering import OP, constructor, sum_bytes, vault
        operations = {value: name for name, value in OP.items()}
        proven = {"STOP", "PUSH0", "PUSH1", "SSTORE", "CALLVALUE"}
        counterexamples = ["import Base", "import ./opcodes.bend as E"]
        for name, image in [("constructor", constructor()[0]), ("dynamic", sum_bytes()), ("vault", vault())]:
            used = set()
            pc = 0
            while pc < len(image):
                op = image[pc]
                pc += 1
                if 0x5f <= op <= 0x7f:
                    used.add(f"PUSH{op - 0x5f}")
                    pc += op - 0x5f
                else:
                    used.add(operations[op])
            print(json.dumps({"target": name, "image_bytes": len(image), "missing_rules": sorted(used - proven)}), flush=True)
            counterexamples.append(f"def {name}_unresolved() -> "
                f"{{E.run(2n,E.Running{{{raw(image)},Nil{{}},Nil{{}},Word.zero(256n),1024n,False{{}}}}) == E.Unknown{{}} : E.Machine}}: {{==}}")
        # The complete programs reach an unsupported instruction with ample
        # stack. These are checked failures of model coverage, never EVM reverts.
        (work / SPIKE / "target_coverage.bend").write_text("\n\n".join(counterexamples) + "\n")
        verify(work, bend, kernel, native, "target_coverage")
        for inputs in ("writes.json", "holdout.json"):
            for module, count in generate(work / SPIKE, ROOT / SPIKE / inputs):
                # Bind an independent read of the final image into the checked
                # proposition (the generator itself may report incorrect bytes).
                image = (work / SPIKE / (module + ".bin")).read_bytes()
                source = (work / SPIKE / (module + ".bend"))
                with source.open("a") as cert:
                    cert.write(f"\ndef image_bytes(+s: E.Slots,+v: N.U256,+room: Nat) -> "
                               f"{{frame0(s,v,room) == E.Running{{{raw(image)},Nil{{}},s,v,1n+1n+room,False{{}}}} : E.Machine}}: {{==}}\n")
                verify(work, bend, kernel, native, module, count)


if __name__ == "__main__":
    main()
