#!/usr/bin/env python3
"""Check a source-native primitive inventory against the reviewed reference export."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "base/refinement"
IDENT = re.compile(r"(?<![.\w])([A-Za-z_]\w*(?:\.\w+)*)")


def inventory(path):
    rows = [line.split() for line in path.read_text().splitlines()]
    return {name: digest for digest, name in rows}


def declarations(paths):
    records = {}
    for path in paths:
        for section in path.read_text().strip().split("\n\n"):
            name, rest = section.split(" : ", 1)
            records.setdefault(name, rest)
    return records


def pinned(names, source):
    for name, expected in names.items():
        ty, body = source[name].rsplit(" =\n", 1)
        # closedKey numbers bound variables and drops indentation.
        assert body.startswith("  ")
        text = re.sub(r"(?<![A-Za-z0-9_])_v(\d+)\b", r"#\1", ty + "\n" + body.strip())
        assert hashlib.sha256(("0" + text).encode()).hexdigest() == expected, name


def operation(name, signature):
    # A Tx is observed by applying its environment, initial state, balance and
    # continuation. Keep every one universal, including the continuation's
    # output Run. Eta-expand the callable input at its point of application.
    arity = {"uniform_3a_send": 3, "uniform_3a_try__send__stipend": 3, "uniform_3a_step": 4, "uniform_3a_entry": 5}[name]
    result = "trace_3a_Reply" if name == "uniform_3a_try__send__stipend" else "Unit" if arity == 3 else "trace_3a_Bytes"
    result_type = "(trace_3a_Run -_v0)"
    prefix, tx = signature.rsplit(" -> ((chain_3a_Tx ", 1)
    assert tx == f"_v0) {result})"
    names = [f"_v{i}" for i in range(arity + 4)]
    env, state, held, cont = names[-4:]
    ktype = f"∀_v20:{result} -> ∀_v21:_v0 -> ∀_v22:numbers_3a_U256 -> {result_type}"
    prefix += f" -> ∀{env}:chain_3a_Env -> ∀{state}:_v0 -> ∀{held}:numbers_3a_U256 -> ∀{cont}:{ktype} -> "
    ni = 1 if arity == 3 else 2
    binders = ["-" if i < ni else "" for i in range(len(names))]
    args = [binders[i] + n for i, n in enumerate(names)]
    if arity >= 4:
        method = arity - 2
        args[method] = f"λ_v20 => ({names[method]} _v20)"
    args[-1] = f"λ_v20 => λ_v21 => λ_v22 => ((({cont} _v20) _v21) _v22)"
    def apply(head):
        for arg in args:
            head = f"({head} {arg})"
        return head
    statement = prefix + "{" + apply("Reviewed." + name) + " == " + apply(name) + " : " + result_type + "}"
    body = "".join("λ" + q + n + " => " for q, n in zip(binders, names)) + "{==}"
    return statement, body


def check(args):
    previous = inventory(PINS / "available-send.sha256")
    current = inventory(PINS / "source.sha256")
    reference, native = declarations(args.reference), declarations(args.source)
    pinned(previous, reference)
    pinned(current, native)
    changes = {n for n in previous if current.get(n) != previous[n]}
    assert not current.keys() - previous.keys(), "new primitive requires its own review"
    rename = {n: "Reviewed." + n for n in changes}

    def prior_terms(text):
        return IDENT.sub(lambda m: rename.get(m[1], m[1]), text)

    book = [name + " : " + native[name] for name in native if name in current]
    for name in sorted(changes):
        book.append(rename[name] + " : " + prior_terms(reference[name]))
    for name in sorted(changes & current.keys()):
        ty = native[name].rsplit(" =\n", 1)[0]
        statement, body = (operation(name, ty) if name.startswith("uniform_3a_") else
                           ("{" + rename[name] + " == " + name + " : " + ty + "}", "{==}"))
        book.append(f"Agreement.{name} : {statement} =\n  {body}")
    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "primitive-equality.bendtt"
        artifact.write_text("\n\n".join(book) + "\n")
        for tool in ([args.tenet.resolve(), "kernel", "--native"], [args.bendtt.resolve()]):
            subprocess.run([*tool, artifact], check=True, timeout=180)
    print(f"Both kernels checked {len(changes & current.keys())} open equalities over the complete {len(current)}-definition native primitive closure")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, nargs="+", required=True)
    for name in ("tenet", "bendtt"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--reference", type=Path, nargs="+", required=True)
    check(p.parse_args())
