#!/usr/bin/env python3
"""Prove the native lender primitive encoding agrees with the reviewed typed library."""

import argparse
from graphlib import TopologicalSorter
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

PINS = Path(__file__).resolve().parents[1] / "base/refinement"
IDENT = re.compile(r"(?<![.\w])([A-Za-z_]\w*(?:\.\w+)*)")


def check(args):
    shared = runpy.run_path(str(args.agreement))
    inventory, declarations, pinned, definition, equality, apply = (
        shared[n] for n in ("inventory", "declarations", "pinned", "definition", "equality", "apply")
    )
    operation, decoded_agreement, value_agreement, applied_contexts = (
        shared[n] for n in ("operation", "decoded_agreement", "value_agreement", "applied_contexts")
    )
    previous = inventory(PINS / "typed-query.sha256")
    current = inventory(PINS / "transient-source.sha256")
    reference, native = declarations(args.reference), declarations(args.source)
    pinned(current, native)
    nominal = {"access_3a_TransientSlot", "access_3a_TransientSlot.arms"}
    if current.keys() - previous.keys() != nominal:
        raise ValueError("unreviewed transient primitive")
    # The newly reviewed single-field ADT is interpreted only by nominal
    # projection. Its concrete tag, single payload, width and clear function
    # are checked independently per contract.
    current = {n: h for n, h in current.items() if n not in nominal}
    pinned(previous, reference)
    changes = {n for n in previous if current.get(n) != previous[n]}
    assert not current.keys() - previous.keys(), "new primitive requires its own review"
    # Share only dependency-identical definitions, or closed values for which
    # the kernel checks unrestricted equality and contextual substitution.
    values = {"reply__bounds_3a_limit": "U32", "runtime_3a_panic": "trace_3a_Bytes"}
    operational = {"uniform_3a_send", "uniform_3a_try__send__stipend", "uniform_3a_step", "uniform_3a_entry"}
    operational.add("uniform_3a_ask")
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
    order = TopologicalSorter(
        {name: sorted((dependencies[name] & copied) - {name}) for name in sorted(copied)}
    )
    for name in order.static_order():
        book.append("Reviewed." + name + " : " + IDENT.sub(translate, reference[name]))
    for name, kind in values.items():
        if native[name].rsplit(" =\n", 1)[0] != kind:
            raise ValueError(f"{name} is no longer a closed {kind} value")
        book.extend(value_agreement(name, kind))
    for name in ("uniform_3a_step", "uniform_3a_send", "uniform_3a_try__send__stipend"):
        book.append(definition("Agreement." + name, *operation(name, native[name].rsplit(" =\n", 1)[0])))
    result = "(trace_3a_Run -_v0)"
    prefix = native["uniform_3a_ask"].rsplit(" =\n", 1)[0].rsplit(" -> ((chain_3a_Tx ", 1)[0]
    prefix += f" -> ∀e:chain_3a_Env -> ∀s:_v0 -> ∀b:numbers_3a_U256 -> ∀k:∀a:_v1 -> ∀s2:_v0 -> ∀v:numbers_3a_U256 -> {result} -> "
    operands = ("-_v0", "-_v1", "_v2", "λz => (_v3 z)", "e", "s", "b", "λz => λx => λy => (((k z) x) y)")
    claim = equality(apply("Reviewed.uniform_3a_ask", *operands), apply("uniform_3a_ask", *operands), result)
    book.append(
        definition(
            "Agreement.uniform_3a_ask",
            prefix + claim,
            "λ-_v0 => λ-_v1 => λ_v2 => λ_v3 => λe => λs => λb => λk => {==}",
        )
    )
    book.append(decoded_agreement(native["uniform_3a_decoded"].rsplit(" =\n", 1)[0]))
    statement, body = operation("uniform_3a_entry", native["uniform_3a_entry"].rsplit(" =\n", 1)[0])
    proof = apply("Agreement.decoded", "-_v0", "-_v1", "(_v2 _v4)", "_v3", "_v5", "_v6", "_v7", "_v8")
    book.append(definition("Agreement.uniform_3a_entry", statement, body.removesuffix("{==}") + proof))
    book.extend(applied_contexts())
    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "primitive-equality.bendtt"
        artifact.write_text("\n\n".join(book) + "\n")
        kernels = ([args.tenet.resolve(), "kernel"], [args.bendtt.resolve()])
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
                raise ValueError(
                    f"a changed prior Some branch did not fail the expected equality: {rejected.stderr[:180]} {rejected.stdout[:180]}"
                )
    print(
        f"Both kernels checked the {len(current)}-definition closure, decoded cases, closed-value substitutions and actual run/bind contexts."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, nargs="+", required=True)
    for name in ("tenet", "bendtt"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--reference", type=Path, nargs="+", required=True)
    p.add_argument("--agreement", type=Path, required=True)
    check(p.parse_args())
