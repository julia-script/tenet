"""Replay scalar uniform initializer and entry outcomes as closed kernel equalities."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from uniform_packed_state import scalar_fields


def data(tag, *fields):
    tail = "()"
    for field in reversed(fields):
        tail = f"({field},{tail})"
    return f"(.{tag},{tail})"


def applications(fn, *args):
    for arg in args:
        fn = f"({fn} {arg})"
    return fn


def word(n, width):
    if n < 0 or n.bit_length() > width:
        raise ValueError("frozen input exceeds its declared width")
    tail = data("WNil")
    for i in reversed(range(width)):
        tail = data("WCon", data("True" if (n >> i) & 1 else "False"), tail)
    return tail


def byte_list(raw):
    tail = data("Nil")
    for v in reversed(raw):
        tail = data("Con", word(v, 8), tail)
    return tail


def blob(corpus, ident):
    value = bytes.fromhex(corpus["blobs"][ident])
    if hashlib.sha256(value).hexdigest() != ident:
        raise ValueError(f"corrupted anchor blob {ident}")
    return value


def integer(obj, key):
    val = obj.get(key, 0)
    return int(val, 16) if isinstance(val, str) else val


def state(corpus, key, address):
    accounts = corpus["states"][key]
    packed = json.dumps(accounts, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(packed).hexdigest() != key:
        raise ValueError(f"corrupted anchor state {key}")
    return accounts.get(address, {})


def source_state(name, fields, account, layout=None):
    if layout is not None:
        return data(name, *(word(value, bits) for value, bits in scalar_fields(layout, fields, account)))
    slots = {int(k, 16): int(v, 16) for k, v in account.get("storage", {}).items() if int(v, 16)}
    if account.get("transient") or set(slots) - set(range(fields)):
        raise ValueError("fixture has storage outside the scalar contract schema")
    return data(name, *(word(slots.get(i, 0), 256) for i in range(fields)))


def proposition(corpus, idx, case, state_name, field_count):
    if case["children"] or case["logs"] or case["status"] not in ("success", "Revert", "WriteProtection"):
        raise ValueError("unsupported leaf frame termination")
    if case["status"] == "WriteProtection" and (not case["static"] or blob(corpus, case["output"])):
        raise ValueError("malformed static write-protection receipt")
    create = case["kind"] == "create"
    address = case["address"]
    env = case["environment"]
    before = state(corpus, case["before"], address)
    after = state(corpus, case["after"], address)
    entered = state(corpus, case["at_entry"], address)
    funded = integer(entered, "balance")
    # U.write represents an attempted static modification by Stop{Nil}.
    # The source carries the failure and return data; the Cancun receipt
    # separately records the exceptional halt and its gas consequence.
    reverted = case["status"] != "success"
    expected_balance = integer(before, "balance") if reverted else funded
    if integer(after, "balance") != expected_balance:
        raise ValueError("unexpected receipt balance for a call-free action")
    initial = "empty__state" if create else source_state(state_name, field_count, entered, corpus.get("storageLayout"))
    expected_state = source_state(state_name, field_count, after, corpus.get("storageLayout"))
    if reverted and (after.get("storage", {}) != before.get("storage", {}) or
                     after.get("transient", {}) != before.get("transient", {})):
        raise ValueError("reverted frozen frame leaked a write")
    payload = blob(corpus, case["constructor_args"] if create else case["data"])
    output = blob(corpus, case["output"])
    if create and not reverted:
        if output != blob(corpus, corpus["runtime"]) or after["code"] != corpus["runtime"]:
            raise ValueError("successful frozen creation returned unexpected runtime")
        output = b""
    environment = data("chain_3a_Env", word(int(case["sender"], 16), 160),
                       word(integer(case, "value"), 256), word(integer(env, "timestamp"), 256),
                       word(integer(env, "block"), 256), word(int(address, 16), 160),
                       word(integer(env, "chain"), 256), data("True" if case["static"] else "False"))
    left = applications("observed__init" if create else "observed__entry",
                        initial, word(funded, 256), environment, byte_list(payload))
    right = data("trace_3a_Stop", byte_list(output)) if reverted else data("trace_3a_Over", expected_state, byte_list(output))
    return f"Anchor{idx} : {{{left} == {right} : (trace_3a_Run -{state_name})}} = {{==}}\n"


def subject_frames(corpus):
    """A factory or Solidity comparison harness can enclose a subject frame."""
    targets = []
    foreign = 0
    creation = blob(corpus, corpus["creation"])
    for root in corpus["cases"]:
        pending = [root]
        while pending:
            case = pending.pop()
            pending.extend(reversed(case["children"]))
            code = blob(corpus, case["code"])
            if case["kind"] == "create":
                matches = ("constructor_args" in case and
                           code == creation + blob(corpus, case["constructor_args"]))
            else:
                matches = case["code"] == corpus["runtime"]
            if matches:
                targets.append(dict(case, environment=root["environment"]))
            else:
                foreign += 1
    if not targets:
        raise ValueError("no frames executed the fixture's recorded creation or runtime image")
    return targets, foreign


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    args.add_argument("--corpus", type=Path, required=True)
    args.add_argument("--source", type=Path, required=True)
    args.add_argument("--check-negative", action="store_true",
                      help="check that a changed successful byte result fails its proposition")
    args.add_argument("--state", required=True)
    args.add_argument("--fields", type=int, required=True)
    config = args.parse_args()
    tenet = config.tenet.resolve()
    with gzip.open(config.corpus) as f:
        corpus = json.load(f)
    if corpus["format"] != 1 or not corpus["cases"]:
        raise ValueError("expected nonempty v1 frozen Cancun corpus")
    expected_source = corpus.get("tenet_source_sha256")
    if expected_source and hashlib.sha256(config.source.read_bytes()).hexdigest() != expected_source:
        raise ValueError("candidate Tenet source differs from the frozen Solidity control")
    cases, foreign = subject_frames(corpus)
    with tempfile.TemporaryDirectory(prefix="tenet-uniform-anchors-") as d:
        book = Path(d) / "anchors.bendtt"
        subprocess.run([tenet, "prove", "--verdict", config.source.resolve(), "-o", book], check=True)
        with book.open("a") as out:
            for i, case in enumerate(cases):
                out.write(proposition(corpus, i, case, config.state, config.fields))
        subprocess.run([tenet, "kernel", book], check=True)
        if config.check_negative:
            changed = next(c.copy() for c in cases if c["kind"] != "create" and c["status"] == "success")
            raw = bytearray(blob(corpus, changed["output"]))
            if raw:
                raw[-1] ^= 1
            else:
                raw.append(1)
            changed["output"] = hashlib.sha256(raw).hexdigest()
            corpus["blobs"][changed["output"]] = raw.hex()
            with book.open("a") as out:
                out.write(proposition(corpus, len(cases), changed, config.state, config.fields))
            rejected = subprocess.run([tenet, "kernel", book], capture_output=True, text=True)
            if not rejected.returncode or f"native type check rejected Anchor{len(cases)}" not in rejected.stderr:
                raise ValueError(f"changed oracle result did not fail the expected theorem: {rejected.stderr}")
    print(f"Both kernels checked {len(cases)} frozen {corpus['project']} frame outcomes; "
          f"{foreign} frames executed other images")


if __name__ == "__main__":
    main()
