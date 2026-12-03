#!/usr/bin/env python3
"""Check native Base source against the pinned frontend using both kernels."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

import foundation_source
import library_source_parity

ROOT = Path(__file__).resolve().parents[1]


def run(command, directory, env=None, success=True):
    result = subprocess.run(command, cwd=directory, env=env, text=True, capture_output=True, timeout=120)
    assert (result.returncode == 0) == success, (command, result.stdout, result.stderr)
    return result.stdout + result.stderr


def definitions(book):
    result = {}
    for definition in filter(None, book.strip().split("\n\n")):
        name, remainder = definition.split(" : ", 1)
        result[name] = remainder.rsplit(" =\n", 1)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--bend", type=Path, required=True)
    args = parser.parse_args()
    tenet, frontend = args.tenet.resolve(), args.bend.resolve() / "bend2"
    base = (ROOT / "base/foundation.tenet").read_text()
    foundation_source.check(base, (frontend / "base.bend").read_text())
    declarations = list(foundation_source.declarations(base))
    probes, symbols = ["import Base"], []
    wrapper_probes = {}
    for i, (kind, name, body) in enumerate(declarations):
        symbol = name.replace("_", "__")
        if kind == "law":
            # The pinned exporter represents each member of a mutually recursive
            # group by a selector, and emits a separate definition for its group.
            binders = [line.strip()[4:] for line in body.splitlines()[1:-1]]
            result = body.splitlines()[-1].strip()
            args = ",".join(arg.split(":")[0].strip().lstrip("+-") for arg in binders)
            probes.append(f"def probe{i}({','.join(binders)}) -> {result}: {name}({args})")
            wrapper_probes[symbol] = f"probe{i}"
            symbols.append(symbol)
            continue
        if f"def {name}(" in body and body.splitlines()[0].endswith("):") and symbol in wrapper_probes:
            continue  # This body fills the signature already probed above.
        symbols.append(symbol)
        if kind == "type":
            sample = {"Maybe": "Maybe<&2,Nat>", "List": "List<&2,Nat>",
                      "Word.Con": "Word.Con<0n>", "Sigma": "Sigma<&2,&2,Nat,_ => Nat>"}.get(name, name)
            probes.append(f"def probe{i}(x: {sample}) -> {sample}: x")
            symbols.append(symbol + ".arms")
            if "\n" not in body:
                symbols.append(symbol + ".efq")
        else:
            header, arguments = library_source_parity.function_signature(body[len("def " + name):])
            probes.append(f"def probe{i}" + header + f": {name}({','.join(arguments)})")
            wrapper_probes[symbol] = f"probe{i}"
    probes.extend([
        "def sub() -> {Nat.sub(4n,2n) == 2n : Nat}: {==}",
        "def underflow() -> {Nat.sub(1n,3n) == 0n : Nat}: {==}",
        "def mul() -> {Nat.mul(3n,3n) == 9n : Nat}: {==}",
        "def literal() -> {U32.is_eq(4294967295,0) == False{} : Bool}: {==}",
        "def size() -> {List.length(&2,Bool,Con{True{},Nil{}}) == 1n : Nat}: {==}",
    ])
    native_env = {k: v for k, v in os.environ.items() if k != "TENET_BEND"}
    native_env["PATH"] = "/nonexistent"
    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        source = directory / "proof.bend"
        source.write_text("\n".join(probes) + "\n")
        run([tenet, "prove", "--check-only", source], directory, native_env)
        run([tenet, "prove", "--verdict", source, "-o", "native.bendtt"], directory)
        run(["bun", frontend / "main.ts", source, "-o", "upstream.bendtt"], directory)
        native = (directory / "native.bendtt").read_text()
        got, expected = definitions(native), definitions((directory / "upstream.bendtt").read_text())
        groups = {name + ".group" for name in symbols}
        assert groups.intersection(expected) == groups.intersection(got)
        symbols.extend(sorted(groups.intersection(expected)))
        # Check the original bodies, including open branches under binders.
        # Each side refers to the same declarations in the same kernel book.
        comparisons = []
        for i, name in enumerate(symbols):
            signature, body = expected[name if name in expected else wrapper_probes[name]]
            actual = got[name][1].strip()
            comparisons.append(f"same{i} : {{{actual} == {body.strip()} : {signature}}} =\n  {{==}}")
        same = directory / "comparison.bendtt"
        same.write_text(native + "\n\n".join(comparisons) + "\n")
        run([tenet, "kernel", same], directory)
        run([subprocess.check_output([tenet, "verifier", "--install"], text=True).strip(), same], directory)
        mutual = """import Base
law descend:
  for n: Nat
  for flag: Bool
  Nat
def next(n: Nat, bits: Bool & Bool) -> Nat:
  (a, b) = bits
  descend(n, b)
def descend(n, flag):
  match n:
    case 0n: 0n
    case 1n+p: next(p, (False{},flag))
def result() -> {descend(5n,True{}) == 0n : Nat}: {==}
"""
        # The upstream frontend permits this forward reference only in Base.
        # Even a structurally decreasing mutual cycle is invalid in a project.
        for body in [mutual, mutual.replace("next(p,", "next(1n+p,")]:
            source.write_text(body)
            run([tenet, "prove", "--check-only", source], directory, native_env, False)
            run(["bun", frontend / "main.ts", source, "--check-only"], directory, success=False)
        source.write_text("import Base\nlaw one:\n  Nat\ndef one(): 1n\n"
                          "def actual() -> {one() == 1n : Nat}: {==}\n")
        run([tenet, "prove", "--check-only", source], directory, native_env)
        run(["bun", frontend / "main.ts", source, "-o", "ordinary.bendtt"], directory)
        for negative in [
            "def bad() -> {Nat.sub(2n,3n) == 1n : Nat}: {==}",
            ("def bad(a: Nat,b: Nat) -> Nat:\n  match a b:\n    case 0n _: 0n\n"
             "    case 1n+p 0n: Nat.add(p,p)\n    case 1n+p 1n+q: Nat.sub(p,q)"),
            ("def bad(n: Nat,b: Bool) -> Nat:\n  match n:\n    case 0n: 0n\n"
             "    case 1n+p:\n      match b:\n        case False{}: Nat.add(p,p)\n        case True{}: p"),
            ("def bad(n: Nat,w: Word(n)) -> Bool:\n  match n w:\n"
             "    case 0n WCon{h,t}: True{}\n    case 1n+p WCon{h,t}: False{}"),
            "def Nat.sub(n: Nat,m: Nat) -> Nat: n",
        ]:
            source.write_text("import Base\n" + negative + "\n")
            run([tenet, "prove", "--check-only", source], directory, native_env, False)
            run(["bun", frontend / "main.ts", source, "--check-only"], directory, success=False)
        library_source_parity.check(ROOT, directory, tenet, frontend, native_env, run, definitions)
        trace = (ROOT / "base/trace.bend").read_text()
        # Keep every trace declaration at the root so the dependency slicer
        # cannot skip an unreferenced theorem, including the recursive ones.
        source.write_text(trace.replace("./numbers.bend", "Tenet.Numbers")
                              .replace("./debits.bend", "Tenet.Debits"))
        run([tenet, "prove", "--check-only", source], directory, native_env)
        run([tenet, "prove", "--verdict", source, "-o", "trace.bendtt"], directory)
        checked = definitions((directory / "trace.bendtt").read_text())
        roots = {n.replace("_", "__") for _, n, _ in foundation_source.declarations(trace)}
        assert roots <= checked.keys()
        # An Over frame requires its invariant and restoration proof.
        bad = "case any Over{s, data}: Unit{}"
        original = "case any Over{s, data}: h"
        assert trace.count(original) == 1
        source.write_text(source.read_text().replace(original, bad))
        output = run([tenet, "prove", "--check-only", source], directory, native_env, False)
        assert "rejected Frame.sound" in output, output
        source.write_text(trace.replace(original, bad))
        run(["bun", frontend / "main.ts", source, "--check-only"], directory, success=False)
        print(f"{len(roots)} original frame declarations and the Frame.sound negative checked")
        modules = {"trace": "Frame", "numbers": "Numbers", "chain": "Chain",
                   "abi": "ABI", "boolean_abi": "BoolABI", "segments": "Segments"}
        for module, templates, old, new in [
            ("affine_segments", ("below", "later", "enter", "resume", "failed", "answered", "initial", "at", "deployed"),
             "      seen(can)\n", "      Unit{}\n"),
            ("chain", ("sound", "deployed"), "move_good(S, T, I, tr, t0, s, b, t, v, h, ok)",
             "Unit{}"),
            ("observations", ("every", "deployed"), "move_inv(S,I,st,b,t,v,seen,ok)",
             "Unit{}"),
            ("runtime", ("keeps__gate", "moves__gate"),
             "case True{}: h\n    case False{}: Unit{}\n\ndef moves_gate",
             "case True{}: Unit{}\n    case False{}: Unit{}\n\ndef moves_gate"),
            ("segments", ("at", "deployed"),
             "h => same => at(S,T,I,tr,R,entry,gifts,keeps,moves,share,p,mid,mb,C.Batch{},clear,e,args,mid,h)",
             "h => same => Unit{}"),
        ]:
            extension = "tenet" if module == "runtime" else "bend"
            original = (ROOT / f"base/{module}.{extension}").read_text()
            native_source = re.sub(r"\./(trace|numbers|chain|abi|boolean_abi|segments)\.bend",
                                   lambda m: "Tenet." + modules[m[1]], original)
            source.write_text(native_source)
            run([tenet, "prove", "--check-only", source], directory, native_env)
            run([tenet, "prove", "--verdict", source, "-o", "whole-module.bendtt"], directory)
            checked = definitions((directory / "whole-module.bendtt").read_text())
            roots = {name.replace("_", "__") for _, name, _ in foundation_source.declarations(original)}
            assert roots <= checked.keys()
            for template in templates:
                assert any(re.fullmatch(re.escape(template) + r"_7e_\d+\.generic0", key)
                           for key in checked), template
            assert native_source.count(old) == 1
            source.write_text(native_source.replace(old, new, 1))
            diagnostic = run([tenet, "prove", "--check-only", source], directory, native_env, False)
            assert "native type check rejected" in diagnostic, diagnostic
            if module in ("affine_segments", "chain", "observations"):
                assert re.search(r"native type check rejected " + templates[0] + r"_7e_\d+\.generic0",
                                 diagnostic), diagnostic
            reference = directory / "wrong-obligation.bend"
            reference.write_text(original.replace(old, new, 1))
            report = run(["bun", frontend / "main.ts", reference, "--check-only"], directory, success=False)
            if module in ("affine_segments", "chain", "observations"):
                assert "Location: " + templates[0] + "\n" in report and "- observed : Unit" in report, report
            print(f"{module}: both kernels checked every original declaration and closed generic")
    print(f"{len(declarations)} upstream source declarations, {len(symbols)} kernel definitions, both kernels agree")
    for path in sorted((ROOT / "base/kernel").glob("*.bendtt")):
        residual = definitions(path.read_text())
        assert set(symbols).isdisjoint(residual), path
        print(f"{path.name}: {len(residual)} kernel definitions remain in the bootstrap book")


if __name__ == "__main__":
    main()
