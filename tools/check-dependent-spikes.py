#!/usr/bin/env python3
"""Check unmodified dependent proof spikes and each reference declaration in both kernels."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(command, cwd, env=None, rejected=None):
    out = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, timeout=180)
    report = out.stdout + out.stderr
    if rejected is None:
        assert out.returncode == 0, (command, report)
    else:
        assert out.returncode == 1 and rejected in report, (command, report)
    return report


def definitions(path):
    return {key: rest.rsplit(" =\n", 1) for key, rest in
            (row.split(" : ", 1) for row in path.read_text().strip().split("\n\n"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--bend", type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    frontend = ["bun", args.bend.resolve() / "bend2/main.ts"]
    pinned = [subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()]
    offline = {**os.environ, "PATH": "/nonexistent", "TENET_BENDTT": "/nonexistent/bendtt"}
    offline.pop("TENET_BEND", None)
    with tempfile.TemporaryDirectory() as work:
        d = Path(work)
        for source, replacing, replacement, blame in [
            (ROOT / "tools/fixtures/tuple-assignments.bend", "use(v,w)", "use(v,v)", "choose"),
            (ROOT / "spike/transition.bend", "LE.succ(a1, b1, h)", "match h:", "LE.succ"),
            (ROOT / "spike/chain.bend", "Both{LE.gift(g, owed, bal, inv), same}", "Both{same, inv}", "gift__good"),
            (ROOT / "tools/fixtures/pattern-shadow.bend", "Box{x} Box{x}: x", "Box{x} Box{y}: x", "is__inner"),
            (ROOT / "tools/fixtures/pattern-default.bend", "Nat.add(value(fallback),v)", "v", "fallback__case"),
        ]:
            filename = source.name
            run([tenet, "prove", "--check-only", source], d, offline)
            native = d / "native.bendtt"
            reference = d / "reference.bendtt"
            run([tenet, "prove", "--verdict", source, "-o", native], d)
            run([*frontend, source, "-o", reference], d)
            run([*pinned, reference], d)
            got, expected = definitions(native), definitions(reference)
            roots = {name.replace("_", "__") for name in re.findall(
                r"^(?:def|type|law) ([\w.]+)", source.read_text(), re.M)}
            assert roots <= expected.keys() <= got.keys()
            # Comparing bodies under binders covers each arithmetic lemma and the
            # full original theorem. Both kernels must check every added equality.
            equalities = []
            for i, (key, (ty, body)) in enumerate(expected.items()):
                equalities.append(f"same{i} : {{{got[key][1].strip()} == {body.strip()} : {ty}}} =\n  {{==}}")
            equivalent = d / "equivalent.bendtt"
            equivalent.write_text(native.read_text() + "\n\n".join(equalities) + "\n")
            run([tenet, "kernel", equivalent], d)
            run([*pinned, equivalent], d)
            negative = d / "negative.bend"
            bad = source.read_text().replace(replacing, replacement)
            assert bad != source.read_text()
            negative.write_text(bad)
            run([tenet, "prove", "--check-only", negative], d, offline, "rejected " + blame)
            run([*frontend, negative, "--check-only"], d, rejected=blame.replace("__", "_"))
            print(f"{source.name}: {len(roots)} named roots and {len(equalities)} checked definition equalities")

        # Each frontend chooses its own private names for static instances.
        # Verify the observable results of the same four independent calls.
        source = ROOT / "tools/fixtures/template-forward.bend"
        run([tenet, "prove", "--check-only", source], d, offline)
        run([tenet, "prove", "--verdict", source, "-o", native], d)
        run([*frontend, source, "-o", reference], d)
        run([*pinned, reference], d)
        roots = {"swap__one", "swap__two", "kept__constant", "used__nested", "evidence", "selected__unit"}
        assert all(roots <= definitions(path).keys() for path in (native, reference))
        for before, after in [("keep_selected(True{},Unit{})", "keep_selected(False{},Unit{})"),
                              ("first(b,a,k)", "first(a,b,k)"),
                              ("first(n,4n,k)", "first(4n,n,k)"),
                              ("preserve(7n,7n,{==})", "preserve(7n,6n,{==})")]:
            negative.write_text(source.read_text().replace(before, after))
            run([tenet, "prove", "--check-only", negative], d, offline, "SOME PROOFS FAIL")
            run([*frontend, negative, "--check-only"], d, rejected="SOME PROOFS FAIL")
        # A runtime input has no closed specialization. The native path must
        # refuse before producing a book.
        negative.write_text(source.read_text() + "\ndef dynamic(x: Nat) -> Nat: first(x,0n,Unit{})\n")
        unavailable = d / "dynamic.bendtt"
        refused = subprocess.run([tenet, "prove", "--verdict", negative, "-o", unavailable],
                                 cwd=d, env=offline, capture_output=True)
        assert refused.returncode and not unavailable.exists()
        print("template-forward.bend: repeated, reordered, mixed and nested closed arguments verified")


if __name__ == "__main__":
    main()
