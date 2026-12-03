#!/usr/bin/env python3
"""Compare the original monad spike and its observable run in both frontends."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

OBSERVATIONS = """\
def owed(s: Vault) -> Nat:
  match s:
    case Vault{n}: n

def saved(r: Run<Vault,Unit>) -> Maybe<&1,Pair(Nat,Nat)>:
  match r:
    case Over{s,u}: None{}
    case Stop{}: None{}
    case Yield{s,n,k}: Some{(owed(s),n)}
    case Ask{s,k}: None{}

def resume(r: Run<Vault,Unit>,s: Vault,b: Nat,rep: Reply) -> Run<Vault,Unit>:
  match r:
    case Over{prev,v}: Stop{}
    case Stop{}: Stop{}
    case Yield{prev,n,k}: k(s,b,rep)
    case Ask{prev,k}: Stop{}

def execute(+a: Nat,who: Nat,value: Nat,old: Nat,b: Nat) -> Run<Vault,Unit>:
  Tx.run(Vault,Unit,withdraw(a),Env{who,value},Vault{old},b)

def snapshot(+a: Nat,who: Nat,value: Nat,+old: Nat,b: Nat) -> {saved(execute(a,who,value,old,b)) == Some{(Nat.sub(old,a),a)} : Maybe<&1,Pair(Nat,Nat)>}: {==}

def on_good(a: Nat,who: Nat,value: Nat,old: Nat,b: Nat,+after: Nat,b2: Nat) -> {resume(execute(a,who,value,old,b),Vault{after},b2,Good{}) == Over{Vault{after},Unit{}} : Run<Vault,Unit>}: {==}

def on_bad(a: Nat,who: Nat,value: Nat,old: Nat,b: Nat,after: Nat,b2: Nat) -> {resume(execute(a,who,value,old,b),Vault{after},b2,Bad{}) == Stop{} : Run<Vault,Unit>}: {==}
"""

GENERIC = """\
import Base

def Box(A: Type) -> Type: A
def Box.pure(-A: Type,x: A) -> Box(A): x
def Box.bind(-A: Type,-B: Type,x: Box(A),f: A -> Box(B)) -> Box(B): f(x)

def sequence(-A: Type,x: A) -> Box(A):
  do Box<A>:
    y : A <- Box.pure(A,x)
    z : A = y
    return z

def roundtrip(-A: Data,+x: A) -> {sequence(A,x) == x : A}: {==}
"""


def run(command, cwd, env=None, rejected=None):
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    if rejected is None:
        assert result.returncode == 0, (command, output)
    else:
        assert result.returncode == 1 and rejected in output, (command, output)
    return output


def definitions(book):
    return {name: rest.rsplit(" =\n", 1) for name, rest in
            (section.split(" : ", 1) for section in book.strip().split("\n\n"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--bend", required=True, type=Path)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    frontend = ["bun", args.bend.resolve() / "bend2/main.ts"]
    reference = [subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()]
    offline = {**os.environ, "PATH": "/nonexistent", "TENET_BENDTT": "/nonexistent/bendtt"}
    offline.pop("TENET_BEND", None)
    original = ROOT / "spike/monad.bend"
    with tempfile.TemporaryDirectory() as work:
        d = Path(work)
        probed = d / "probed.bend"
        probed.write_text(original.read_text() + "\n" + OBSERVATIONS)
        generic = d / "generic.bend"
        generic.write_text(GENERIC)
        for source in (original, probed, generic):
            run([tenet, "prove", "--check-only", source], d, offline)
            run([tenet, "prove", "--verdict", source, "-o", "native.bendtt"], d)
            run([*frontend, source, "-o", d / "pinned.bendtt"], d)
            run([*reference, d / "pinned.bendtt"], d)
            native = (d / "native.bendtt").read_text()
            seen = definitions(native)
            expected = definitions((d / "pinned.bendtt").read_text())
            roots = {name.replace("_", "__") for name in re.findall(
                r"^(?:def|type) ([\w.]+)", source.read_text(), re.M)}
            assert roots <= seen.keys() and roots <= expected.keys(), roots - (seen.keys() & expected.keys())
            if source != original:
                continue

            # The pinned exporter eta-expands function-valued arms in these
            # two definitions. The observation proofs above cover the snapshot
            # and the entirety of both resumed runs for arbitrary input frames.
            comparisons = []
            for i, (name, (sig, body)) in enumerate(expected.items()):
                if name not in {"paid", "withdraw"}:
                    actual = seen[name][1].strip()
                    comparisons.append(f"same{i} : {{{actual} == {body.strip()} : {sig}}} =\n  {{==}}")
            comparison = d / "comparison.bendtt"
            comparison.write_text(native + "\n\n".join(comparisons) + "\n")
            run([tenet, "kernel", comparison], d)
            run([*reference, comparison], d)

        controls = [
            (GENERIC + "\ndef duplicate(-A: Type,x: A) -> Box(Pair(A,A)):\n"
             "  do Box<Pair(A,A)>:\n    y : A <- Box.pure(A,x)\n    return (y,y)\n", "duplicate"),
            (probed.read_text().replace("Some{(Nat.sub(old,a),a)}", "Some{(old,a)}"), "snapshot"),
        ]
        for source, name in controls:
            negative = d / "negative.bend"
            negative.write_text(source)
            run([tenet, "prove", "--check-only", negative], d, offline, "rejected " + name)
            run([*frontend, negative, "--check-only"], d, rejected=name)

        for filename, names, definition, binders in [
            ("dao.bend", ("at_the_call", "after_the_call"), "bad__keeps.go", 8),
            ("twice.bend", ("second_payment",), "twice__moves.end", 3),
        ]:
            source = ROOT / "spike" / filename
            lines = source.read_text().splitlines()
            output = run([tenet, "prove", "--check-only", source], d, offline, "unfilled proof hole")
            assert f"native type check reached ?{names[0]} in {definition} under {binders} binders" in output, output
            emitted = d / "incomplete.bendtt"
            run([tenet, "prove", "--verdict", source, "-o", emitted], d, rejected="SOME PROOFS FAIL")
            assert not emitted.exists()
            for name in names:
                token = "?" + name
                line, column = next((n, row.index(token) + 1) for n, row in enumerate(lines, 1) if token in row)
                assert f"{source}:{line}:{column}: unfilled proof hole {token}" in output, output
            run([*frontend, source, "--check-only"], d, rejected="?" + names[0])

        imported = d / "unfinished.bend"
        imported.write_bytes(b'import Base\r\n# ?comment\r\ndef label() -> String: "?quoted"\r\n'
                             b'def outstanding() -> Nat: ?unfinished\r\n')
        importer = d / "importer.bend"
        importer.write_text("import ./unfinished.bend as Other\ndef root() -> Nat: Other.outstanding()\n")
        output = run([tenet, "prove", "--check-only", importer], d, offline, "?unfinished")
        assert f"{imported}:4:27: unfilled proof hole ?unfinished" in output, output
        assert output.count("unfilled proof hole") == 1, output

        early = d / "early.bend"
        early.write_text("import Base\ndef earlier() -> Nat: True{}\ndef later() -> Nat: ?later_goal\n")
        output = run([tenet, "prove", "--check-only", early], d, offline, "failed before reaching a proof hole")
        assert "native type check reached" not in output, output

    print("Both kernels checked the original monad, polymorphic do-blocks, yield state and both reply outcomes.")


if __name__ == "__main__":
    main()
