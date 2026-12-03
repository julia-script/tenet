#!/usr/bin/env python3
"""Check a source-native primitive inventory against the reviewed reference export."""
import argparse
from graphlib import TopologicalSorter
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


def apply(head, *args):
    for arg in args:
        head = f"({head} {arg})"
    return head


def definition(name, statement, body):
    return f"{name} : {statement} =\n  {body}"


def equality(left, right, kind):
    return "{" + left + " == " + right + " : " + kind + "}"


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
    statement = prefix + equality(apply("Reviewed." + name, *args), apply(name, *args), result_type)
    body = "".join("λ" + q + n + " => " for q, n in zip(binders, names)) + "{==}"
    return statement, body


def decoded_agreement(signature):
    # An arbitrary decoder can return either constructor. The Some branch
    # must apply the already verified step to the decoded call itself.
    transaction = signature.rsplit(" -> ((chain_3a_Tx ", 1)[0]
    run = "(trace_3a_Run -_v0)"
    continuation = f"∀r:trace_3a_Bytes -> ∀x:_v0 -> ∀v:numbers_3a_U256 -> {run}"
    prefix = transaction + f" -> ∀e:chain_3a_Env -> ∀s:_v0 -> ∀b:numbers_3a_U256 -> ∀k:{continuation} -> "
    args = ("-_v0", "-_v1", "_v2", "λz => (_v3 z)", "e", "s", "b",
            "λz => λx => λy => (((k z) x) y)")
    name = "uniform_3a_decoded"
    statement = prefix + equality(apply("Reviewed." + name, *args), apply(name, *args), run)
    bind = "λ_v3 => λe => λs => λb => λk => "
    some = apply("Agreement.uniform_3a_step", "-_v0", "-_v1", "_v3", "item", "e", "s", "b", "k")
    proof = ("λ-_v0 => λ-_v1 => λ{(,):λ{.None:λ{():" + bind + "{==}; λ{}}; "
             "λ{.Some:λ{(,):λitem => λ{():" + bind + some + "; λ{}}}; λ{}}}}")
    return definition("Agreement.decoded", statement, proof)


def applied_contexts():
    # Check the real call shapes used by the translator, including a bare
    # method, the Tx.run terminal and any continuation supplied to Tx.bind.
    terminal = "λr => λx => λv => (.trace_3a_Over,(x,(r,())))"
    run = "(trace_3a_Run -S)"
    frame = "∀e:chain_3a_Env -> ∀s:S -> ∀funded:numbers_3a_U256 -> "
    entry_type = ("∀-S:*(.Q2) -> ∀-C:*(.Q2) -> ∀dec:∀raw:trace_3a_Bytes -> ((Maybe -.Q2) -C) -> "
                  "∀m:∀c:C -> (uniform_3a_Method -S) -> ∀raw:trace_3a_Bytes -> " + frame)

    def entry(name):
        tx = apply(name, "-S", "-C", "dec", "m", "raw")
        return apply("uniform_3a_run", "-S", tx, "e", "s", "funded")

    def send(name, kind):
        tx = apply("chain_3a_Tx.bind", "-S", "-"+kind, "-trace_3a_Bytes", apply(name, "-S", "addr", "pay"), "next")
        return apply("uniform_3a_run", "-S", tx, "e", "s", "funded")

    invoke = equality(entry("Reviewed.uniform_3a_entry"), entry("uniform_3a_entry"), run)
    witness = apply("Agreement.uniform_3a_entry", "-S", "-C", "dec", "m", "raw", "e", "s", "funded", terminal)
    closed_entry = definition("Agreement.running_entry", entry_type + invoke,
                              "λ-S => λ-C => λdec => λm => λraw => λe => λs => λfunded => " + witness)
    results = [closed_entry]
    for operation, kind, claim in (("uniform_3a_send", "Unit", "bound_send"),
                                   ("uniform_3a_try__send__stipend", "trace_3a_Reply", "bound_stipend")):
        send_type = ("∀-S:*(.Q2) -> ∀addr:trace_3a_Address -> ∀pay:numbers_3a_U256 -> "
                     f"∀next:∀u:{kind} -> ((chain_3a_Tx S) trace_3a_Bytes) -> " + frame.replace("∀e:", "∀+e:"))
        resume = "λu => λs2 => λv2 => " + apply("next", "u", "e", "s2", "v2", terminal)
        proof = apply("Agreement." + operation, "-S", "addr", "pay", "e", "s", "funded", resume)
        statement = send_type + equality(send("Reviewed."+operation, kind), send(operation, kind), run)
        results.append(definition("Agreement."+claim, statement,
                                  "λ-S => λaddr => λpay => λnext => λ+e => λs => λfunded => " + proof))
    return results


def value_agreement(name, kind):
    previous = "Reviewed." + name
    claim = "Agreement." + name
    # Full equality of these two closed values permits substitution even deep
    # below functions. The operational equality of a Tx never serves as such
    # a cut. Check substitution under an arbitrary copyable-input context.
    context = f"∀-R:*(.Q1) -> ∀-f:∀+x:{kind} -> R -> "
    original = apply("f", "+" + previous)
    motive = equality(original, apply("f", "+x"), "R")
    return [definition(claim, equality(previous, name, kind), "{==}"),
            definition(claim + ".context", context + equality(original, apply("f", "+" + name), "R"),
                       f"λ-R => λ-f => %{claim}:x,h => {motive}; {{==}}")]


def check(args):
    previous = inventory(PINS / "available-send.sha256")
    current = inventory(PINS / "source.sha256")
    reference, native = declarations(args.reference), declarations(args.source)
    pinned(previous, reference)
    pinned(current, native)
    changes = {n for n in previous if current.get(n) != previous[n]}
    assert not current.keys() - previous.keys(), "new primitive requires its own review"
    # Share only dependency-identical definitions, or closed values for which
    # the kernel checks unrestricted equality and contextual substitution.
    values = {"reply__bounds_3a_limit": "U32", "runtime_3a_panic": "trace_3a_Bytes"}
    operational = {"uniform_3a_send", "uniform_3a_try__send__stipend", "uniform_3a_step", "uniform_3a_entry"}
    if changes & current.keys() != values.keys() | operational:
        raise ValueError("changed primitive inventory requires a fresh classification")
    dependencies = {name: set(IDENT.findall(reference[name])) & previous.keys() for name in previous}
    copied = set(changes)
    while True:
        affected = {name for name in previous if dependencies[name] & (copied - values.keys())}
        if affected <= copied:
            break
        copied.update(affected)
    def translate(match):
        name = match[1]
        return "Reviewed." + name if name in copied - values.keys() else name

    book = [name + " : " + native[name] for name in native if name in current]
    order = TopologicalSorter({name: sorted((dependencies[name] & copied) - {name}) for name in sorted(copied)})
    for name in order.static_order():
        book.append("Reviewed." + name + " : " + IDENT.sub(translate, reference[name]))
    for name, kind in values.items():
        if native[name].rsplit(" =\n", 1)[0] != kind:
            raise ValueError(f"{name} is no longer a closed {kind} value")
        book.extend(value_agreement(name, kind))
    for name in ("uniform_3a_step", "uniform_3a_send", "uniform_3a_try__send__stipend"):
        book.append(definition("Agreement." + name, *operation(name, native[name].rsplit(" =\n", 1)[0])))
    book.append(decoded_agreement(native["uniform_3a_decoded"].rsplit(" =\n", 1)[0]))
    statement, body = operation("uniform_3a_entry", native["uniform_3a_entry"].rsplit(" =\n", 1)[0])
    proof = apply("Agreement.decoded", "-_v0", "-_v1", "(_v2 _v4)", "_v3", "_v5", "_v6", "_v7", "_v8")
    book.append(definition("Agreement.uniform_3a_entry", statement, body.removesuffix("{==}") + proof))
    book.extend(applied_contexts())
    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "primitive-equality.bendtt"
        artifact.write_text("\n\n".join(book) + "\n")
        kernels = ([args.tenet.resolve(), "kernel", "--native"], [args.bendtt.resolve()])
        for tool in kernels:
            subprocess.run([*tool, artifact], check=True, timeout=180)

        # A well-typed prior dispatcher that stops a decoded call must fail
        # the equality at the Some branch, even though its signature matches.
        prior_dispatch = next(i for i, d in enumerate(book) if d.startswith("Reviewed.uniform_3a_decoded : "))
        old_step = "Reviewed.uniform_3a_step"
        bad = "λ-S => λ-C => λm => λcall => (((uniform_3a_halt -S) -trace_3a_Bytes) (.Nil,()))"
        if book[prior_dispatch].count(old_step) != 1:
            raise ValueError("decoded call must use the reviewed side's step")
        book[prior_dispatch] = book[prior_dispatch].replace(old_step, "Changed.step", 1)
        step_type = native["uniform_3a_step"].rsplit(" =\n", 1)[0]
        book.insert(prior_dispatch, definition("Changed.step", step_type, bad))
        artifact.write_text("\n\n".join(book) + "\n")
        for tool in kernels:
            rejected = subprocess.run([*tool, artifact], capture_output=True, text=True, timeout=180)
            if rejected.returncode != 1 or "Agreement.decoded" not in rejected.stdout + rejected.stderr:
                raise ValueError(f"a changed prior Some branch did not fail the expected equality: {rejected.stderr[:180]} {rejected.stdout[:180]}")
    print(f"Both kernels checked the {len(current)}-definition closure, decoded cases, closed-value substitutions and actual run/bind contexts.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, nargs="+", required=True)
    for name in ("tenet", "bendtt"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--reference", type=Path, nargs="+", required=True)
    check(p.parse_args())
