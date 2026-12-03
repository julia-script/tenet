#!/usr/bin/env python3
"""Authenticate the complete source-only Pair primitive closure and prove its changed operations."""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "base/refinement"
SHARED = runpy.run_path(str(ROOT / "tools/check-source-refinement-base.py"))
PROFILES = (
    "optional-result",
    "binary-blob",
    "nested-address-maps",
    "v1-account",
    "word-order",
    "checked-multiply",
    "value-loop",
    "available-send",
    "transient-wrapper",
)
NEW = {"uniform_3a_has__code", "access_3a_v1__unit"}
CHANGED = {
    "division_3a_ones__divide",
    "reply__bounds_3a_limit",
    "uniform_3a_ask",
    "uniform_3a_entry",
    "uniform_3a_step",
    "trace_3a_Run",
    "trace_3a_Run.arms",
}


def digest(record):
    annotation, body = record.split(" =\n  ", 1)
    return hashlib.sha256(
        ("0" + re.sub(r"(?<![A-Za-z0-9_])_v(\d+)\b", r"#\1", annotation + "\n" + body)).encode()
    ).hexdigest()


def authenticated(native, previous):
    inventory = {}
    for profile in PROFILES:
        for name, value in SHARED["inventory"](PINS / (profile + ".sha256")).items():
            inventory.setdefault(name, set()).add(value)
    actual = SHARED["inventory"](PINS / "code-presence-source.sha256")
    if actual.keys() != (native.keys() & inventory.keys()) | NEW:
        raise ValueError("source Pair profile changed")
    SHARED["pinned"](actual, native)
    for name in actual:
        missing = set(SHARED["IDENT"].findall(native[name])) & (native.keys() - actual.keys())
        if missing:
            raise ValueError(f"untracked {name} dependencies {missing}")
    if {n for n in actual if n in inventory and actual[n] not in inventory[n]} != CHANGED:
        raise ValueError("changed existing primitives require review")
    for n in CHANGED | {"uniform_3a_decoded", "U32.lit4096"}:
        if digest(previous[n]) not in inventory[n]:
            raise ValueError(f"unexpected previous {n}")
    # The extension appends one alternative. Check the full payload types of
    # all five previous alternatives as well as the new observation type.
    case = (
        "λ{.trace_3a_InspectCode:Σ_v1:trace_3a_Address -> Σ_v2:∀_v2:Bool -> (trace_3a_Run -_v0) -> <()>; λ{}}"
    )
    for name in ("trace_3a_Run", "trace_3a_Run.arms"):
        extended = native[name].replace(",trace_3a_InspectCode> ", "> ")
        if name.endswith(".arms"):
            if extended.count(case) != 1:
                raise ValueError("unexpected code observation payload")
            extended = extended.replace(case, "λ{}")
        if extended != previous[name]:
            raise ValueError(f"previous run alternatives changed in {name}")
    return actual


def agreement_book(old, new):
    h = SHARED
    apply, definition, equality = (h[k] for k in ("apply", "definition", "equality"))
    book = []
    # Named closed literal is included verbatim from the prior frontend.
    book.append("U32.lit4096 : " + old["U32.lit4096"])
    book.append("Reviewed.reply__bounds_3a_limit : " + old["reply__bounds_3a_limit"])
    book += h["value_agreement"]("reply__bounds_3a_limit", "U32")
    for n in [
        "division_3a_ones__divide",
        "uniform_3a_step",
        "uniform_3a_decoded",
        "uniform_3a_entry",
        "uniform_3a_ask",
    ]:
        t = old[n]
        if n == "division_3a_ones__divide":
            t = t.replace(n, "Reviewed." + n)
        if n == "uniform_3a_decoded":
            t = t.replace("uniform_3a_step", "Reviewed.uniform_3a_step")
        if n == "uniform_3a_entry":
            t = t.replace("uniform_3a_decoded", "Reviewed.uniform_3a_decoded")
        book.append("Reviewed." + n + " : " + t)
    # Both functions recurse on the predecessor. Its binder is copyable in
    # the source frontend and it is also used as an erased step index.
    n = "division_3a_ones__divide"

    def answer_type(length, k):
        return apply("Pair", "-" + apply("Word", length), "-" + apply("Word", k))

    def divide(who, n):
        return apply(who, n, "+k", "+b", "r")

    def step(t):
        return apply("division_3a_ones__step", "-p", "+k", "+b", t)

    sig = "∀+n:Nat -> ∀+k:Nat -> ∀+b:(Word k) -> ∀+r:(Word k) -> " + equality(
        divide("Reviewed." + n, "n"), divide(n, "n"), answer_type("n", "k")
    )
    ih = apply("Agreement.divide", "+p", "+k", "+b", "+r")
    motive = equality(step(divide("Reviewed." + n, "p")), step("v"), answer_type("(.Succ,(p,()))", "k"))
    body = (
        "λ{(,):λ{.Zero:λ{():λ+k => λ+b => λ+r => {==}; λ{}}; λ{.Succ:λ{(,):λ+p => λ{():λ+k => λ+b => λ+r => %"
        + ih
        + ":v,h => "
        + motive
        + "; {==}; λ{}}}; λ{}}}}"
    )
    book.append(definition("Agreement.divide", sig, body))
    name = "uniform_3a_step"
    book.append(definition("Agreement." + name, *h["operation"](name, new[name].rsplit(" =\n", 1)[0])))
    name = "uniform_3a_ask"
    prefix = new[name].rsplit(" =\n", 1)[0].rsplit(" -> ((chain_3a_Tx ", 1)[0]
    result = "(trace_3a_Run -_v0)"
    prefix += f" -> ∀e:chain_3a_Env -> ∀s:_v0 -> ∀b:numbers_3a_U256 -> ∀k:∀a:_v1 -> ∀s2:_v0 -> ∀v:numbers_3a_U256 -> {result} -> "
    ops = ("-_v0", "-_v1", "_v2", "λz => (_v3 z)", "e", "s", "b", "λz => λx => λy => (((k z) x) y)")
    book.append(
        definition(
            "Agreement." + name,
            prefix + equality(apply("Reviewed." + name, *ops), apply(name, *ops), result),
            "λ-_v0 => λ-_v1 => λ_v2 => λ_v3 => λe => λs => λb => λk => {==}",
        )
    )
    book.append(h["decoded_agreement"](new["uniform_3a_decoded"].rsplit(" =\n", 1)[0]))
    statement, proof = h["operation"]("uniform_3a_entry", new["uniform_3a_entry"].rsplit(" =\n", 1)[0])
    book.append(
        definition(
            "Agreement.uniform_3a_entry",
            statement,
            proof.removesuffix("{==}")
            + apply("Agreement.decoded", "-_v0", "-_v1", "(_v2 _v4)", "_v3", "_v5", "_v6", "_v7", "_v8"),
        )
    )
    book.append(h["applied_contexts"]()[0])
    result = "(trace_3a_Run -S)"
    prefix = f"∀-S:*(.Q2) -> ∀to:trace_3a_Address -> ∀e:chain_3a_Env -> ∀s:S -> ∀b:numbers_3a_U256 -> ∀k:∀bit:Bool -> ∀next:S -> ∀value:numbers_3a_U256 -> {result} -> "
    book.append(
        definition(
            "Agreement.inspect",
            prefix
            + equality(
                apply("uniform_3a_has__code", "-S", "to", "e", "s", "b", "k"),
                "(.trace_3a_InspectCode,(to,(λbit => (((k bit) s) b),())))",
                result,
            ),
            "λ-S => λto => λe => λs => λb => λk => {==}",
        )
    )
    book.append(
        definition(
            "Agreement.v1void",
            "∀raw:trace_3a_Bytes -> "
            + equality(apply("access_3a_v1__unit", "raw"), "(.Some,((.Unit,()),()))", "((Maybe -.Q2) -Unit)"),
            "λraw => {==}",
        )
    )
    return book


def check(args):
    old = SHARED["declarations"]([args.reference])
    new = SHARED["declarations"]([args.source])
    hashes = authenticated(new, old)
    items = [name + " : " + record for name, record in new.items() if name in hashes]
    items.extend(agreement_book(old, new))
    with tempfile.TemporaryDirectory() as temp:
        filename = Path(temp) / "agreement.bendtt"

        def store(declarations):
            filename.write_text("\n\n".join(declarations) + "\n")

        store(items)
        subprocess.run([args.tenet.resolve(), "kernel", filename], check=True)
        controls = [
            (
                "Reviewed.division_3a_ones__divide",
                "(.Tuple,((.WNil,()),(_v2,())))",
                "(.Tuple,((.WNil,()),((Word.zero _v0),())))",
                "Agreement.divide",
            ),
            ("Agreement.inspect", "(((k bit) s) b)", "(((k (.False,())) s) b)", "Agreement.inspect"),
            ("Agreement.v1void", "(.Some,((.Unit,()),()))", "(.None,())", "Agreement.v1void"),
        ]
        for target, text, replacement, expected in controls:
            altered = list(items)
            index = next(i for i, item in enumerate(items) if item.startswith(target + " : "))
            if altered[index].count(text) != 1:
                raise ValueError(f"control moved in {target}")
            altered[index] = altered[index].replace(text, replacement)
            store(altered)
            for compiler in ([args.tenet.resolve(), "kernel", "--native"], [args.bendtt.resolve()]):
                result = subprocess.run([*compiler, filename], capture_output=True, text=True)
                if result.returncode != 1 or expected not in result.stdout + result.stderr:
                    raise ValueError(f"{target} mutation did not fail at {expected}: {result.stderr[:160]}")
    print(
        f"Both kernels checked the {len(hashes)}-definition dependency closure, open division, dispatch, query, code-presence and void-return agreements, and all three mutations."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "bendtt", "source", "reference"):
        parser.add_argument("--" + name, type=Path, required=True)
    check(parser.parse_args())
