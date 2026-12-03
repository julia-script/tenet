"""Replay original compiler-generated inputs with a fresh independent Cancun VM per frame."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from foreign import foreign, quantity
from instrument import BASE

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anchor_observations import Corpus, canonical, digest, restore


class GeneratedCorpus(Corpus):
    def __init__(self, name, artifact):
        super().__init__(name, artifact)
        self.prior_logs = {}

    def wrap(self, kind, invoke, state, msg, tx, parent):
        # Capture logs the calling contract emitted before each external entry.
        # They can disappear from the final receipt if the parent later reverts.
        exposed = self.frames[-1]["children"] if self.frames else None
        if exposed is None or parent is None or (self.active and self.active[-1] is msg):
            return super().wrap(kind, invoke, state, msg, tx, parent)
        index = len(exposed)
        logs = [
            [a.hex(), [hex(t) for t in topics], self.blob(data)]
            for a, topics, data in parent.get_log_entries()
        ]
        result = super().wrap(kind, invoke, state, msg, tx, parent)
        self.prior_logs[id(exposed[index])] = logs
        return result


def address(value):
    return value.to_bytes(20, "big")


def slots(raw):
    return {hex(quantity(k)): hex(quantity(v)) for k, v in raw if quantity(v)}


def trace(corpus, row):
    def logs(items):
        return [
            [
                address(quantity(a)).hex(),
                [hex(quantity(t)) for t in topics],
                corpus.blob(bytes.fromhex(data)),
            ]
            for a, topics, data in items
        ]

    reverted, output, balance, storage, transient, events, calls = row
    return {
        "status": "Revert" if reverted else "success",
        "output": corpus.blob(bytes.fromhex(output)),
        "balance": hex(quantity(balance)),
        "storage": slots(storage),
        "transient": slots(transient),
        "logs": logs(events),
        "calls": [
            {
                "address": address(quantity(a)).hex(),
                "value": hex(quantity(v)),
                "data": corpus.blob(bytes.fromhex(d)),
                "static": st,
                "balance": hex(quantity(b)),
                "storage": slots(s),
                "transient": slots(t),
                "priorLogs": logs(prev),
                "ok": ok,
                "output": corpus.blob(bytes.fromhex(resp)),
                "returnedBalance": hex(quantity(back)),
                "depth": depth,
            }
            for a, v, d, st, b, s, t, prev, ok, resp, back, depth in calls
        ],
    }


def comparison(corpus, expected, actual, root, path=""):
    changes = []

    def equal(field, a, b):
        if a != b:
            changes.append(path + field)

    def account(snapshot):
        return corpus.data["states"][snapshot].get(root, {})

    end = account(actual["after"])
    status = actual["status"]
    equal("status", status if status in ("success", "Revert") else "exceptional", expected["status"])
    if expected.get("fault") == "WriteInStaticFrame":
        equal("fault", status, "WriteProtection")
    for field in ("output", "logs"):
        equal(field, actual[field], expected[field])
    for field, default in (("balance", "0x0"), ("storage", {}), ("transient", {})):
        equal(field, end.get(field, default), expected[field])
    children = actual["children"]
    equal("callCount", len(children), len(expected["calls"]))
    for i, (call, other) in enumerate(zip(expected["calls"], children)):
        prefix = f"call[{i}]."
        for field in ("address", "value", "data", "static", "output"):
            equal(prefix + field, call[field], other[field])
        equal(prefix + "ok", call["ok"], other["status"] == "success")
        equal(prefix + "priorLogs", call["priorLogs"], corpus.prior_logs[id(other)])
        entered = account(other["at_entry"])
        for field, default in (("storage", {}), ("transient", {}), ("balance", "0x0")):
            equal(prefix + field, call[field], entered.get(field, default))
        equal(
            prefix + "returnedBalance",
            call["returnedBalance"],
            account(other["after"]).get("balance", "0x0"),
        )
    return changes


def compare_tree(corpus, outcome, callbacks, observed):
    root = observed["address"]
    differences = comparison(corpus, outcome, observed, root)
    nested = []

    def collect(frame):
        for child in frame["children"]:
            if child["address"] == root and child["code"] == corpus.data["runtime"]:
                nested.append(child)
            collect(child)

    collect(observed)
    if len(nested) != len(callbacks):
        differences.append("callbackCount")
    for i, (expected, actual) in enumerate(zip(callbacks, nested)):
        differences += comparison(corpus, expected, actual, root, f"callback[{i}].")
    prior = [corpus.prior_logs[id(c)] for c in observed["children"]]
    child_prior = [[corpus.prior_logs[id(c)] for c in n["children"]] for n in nested]
    return differences, prior, child_prior


def parse(path):
    tag = None
    schedule = None
    keys = {}
    terms = {}
    term = None
    rows = []
    checked = False
    for ln, line in enumerate(path.read_text().splitlines(), 1):
        if line == "ALL PROOFS CHECK":
            checked = True
        if not line.startswith("TENET_"):
            continue
        event, payload = line.split(" ", 1)
        if event == "TENET_LITERAL" or event == "TENET_CLOSED":
            saved = {"source": payload} if event == "TENET_LITERAL" else {"nodes": json.loads(payload)}
            term = digest(canonical(saved))
            terms[term] = saved
            continue
        row = json.loads(payload)
        if event == "TENET_SOURCE":
            tag, schedule, term = row, None, None
        elif event == "TENET_SCHEDULE":
            if schedule is not None:
                raise ValueError(f"{path}:{ln}: two schedules for a single frame")
            schedule = row
        elif event == "TENET_KEYS":
            for k, b, d in row:
                key, base = quantity(k), quantity(b)
                if keccak(key.to_bytes(32, "big") + base.to_bytes(32, "big")) != quantity(d).to_bytes(
                    32, "big"
                ):
                    raise ValueError("incorrect mapping key preimage")
                keys[hex(quantity(d))] = [hex(key), hex(base)]
        elif event in ("TENET_FRAME", "TENET_STATIC_FAULT"):
            if not tag:
                raise ValueError(f"{path}:{ln}: missing source tag")
            if tag[0] != "prepare" and term is None:
                raise ValueError(f"{path}:{ln}: missing original source state")
            rows.append((tag, schedule, term, row))
            if tag[0] != "testMethod":
                term = None
            schedule = None
        else:
            raise ValueError(f"unknown probe event {event}")
    if not checked or not rows or schedule is not None:
        raise ValueError(f"{path}: incomplete baseline run")
    return rows, keys, terms


def record(name, artifact, log):
    corpus = GeneratedCorpus(name, artifact)
    data = corpus.data
    rows, keys, terms = parse(log)
    data.update(
        original=[],
        logicalStates=terms,
        mappingPreimages=keys,
        abi=artifact["abi"],
        storageLayout=artifact["storageLayout"],
        generator=BASE,
    )
    vm = corpus.vm()
    signatures = []
    for entry in artifact["abi"]:
        if entry["type"] == "receive":
            signatures.append("receive()")
        elif entry["type"] == "function":
            signatures.append(
                entry["name"] + "(" + ",".join(arg["type"] for arg in entry["inputs"]) + ")"
            )
    for tag, schedule, term, row in rows:
        code, calldata, env, storage, transient, responses = row[:6]
        root, sender, value, credited, timestamp, number, chain = map(quantity, env[:7])
        before = credited if root == sender else credited - value
        if before < 0:
            raise ValueError("credited account has impossible prebalance")
        prestate = {
            address(root).hex(): {
                "balance": hex(before),
                "storage": slots(storage),
                "transient": slots(transient),
            }
        }
        bytecode = bytes.fromhex(code)
        create = bytecode != corpus.runtime
        if not create:
            prestate[address(root).hex()]["code"] = data["runtime"]
        if sender != root:
            prestate[address(sender).hex()] = {"balance": hex(value)}
        static_fault = len(row) == 6
        exceptional = static_fault
        if static_fault:
            outcome = [True, "", hex(credited), storage, transient, [], []]
            callbacks = []
        else:
            outcome, callbacks, exceptional = row[6:]
        supplied = schedule[0] if schedule else responses
        doubles = foreign(outcome[6], supplied, schedule, root, sender)
        for account, (program, funds) in doubles.items():
            fields = prestate.setdefault(address(account).hex(), {})
            fields["balance"] = hex(int(fields.get("balance", "0"), 16) + funds)
            fields["code"] = corpus.blob(program)
        environment = {
            "timestamp": timestamp,
            "block": number,
            "chain": chain,
            "coinbase": "00" * 20,
            "gas_price": 0,
            "origin": address(sender).hex(),
            "gas_limit": 30_000_000,
            "base_fee": 0,
            "difficulty": 0,
            "random": "00" * 32,
        }
        # save the format:1 snapshot through the VM after restoration, suppressing
        # empty/zero fields exactly as replay-anchors does for independent fixtures.
        state = restore(vm, {**data, "states": {"input": prestate}}, "input", environment)
        msg = Message(
            gas=30_000_000,
            to=b"" if create else address(root),
            sender=address(sender),
            value=value,
            data=bytes.fromhex(calldata),
            code=bytecode,
            create_address=address(root) if create else None,
            is_static=env[7],
        )
        tx = BaseTransactionContext(0, address(sender))
        invoke = (
            state.computation_class.apply_create_message
            if create
            else state.computation_class.apply_message
        )
        invoke(state, msg, tx)
        observed = data["cases"][-1]
        want = trace(corpus, outcome)
        if exceptional:
            want["status"] = "exceptional"
        if static_fault:
            want["fault"] = "WriteInStaticFrame"
        if outcome[0]:
            want["balance"] = hex(before)
        callbackReceipts = [trace(corpus, child) for child in callbacks]
        differences, prior, nested_prior = compare_tree(corpus, want, callbackReceipts, observed)
        data["original"].append(
            {
                "source": tag[0],
                "methodIndex": tag[1],
                "variant": tag[2],
                "method": signatures[tag[1]] if tag[0] in ("modelCases", "testMethod") else None,
                "state": term,
                "creditedBalance": hex(credited),
                "responses": supplied,
                "callbackCounts": schedule[1] if schedule else [],
                "callbackInputs": schedule[2] if schedule else [],
                "cancunPriorLogs": prior,
                "cancunCallbackPriorLogs": nested_prior,
                "outcome": want,
                "callbacks": callbackReceipts,
                "differences": differences,
            }
        )
    variants = {
        (label["methodIndex"], label["variant"])
        for label in data["original"]
        if label["source"] == "testMethod"
    }
    methods = sum(item["type"] in ("function", "receive") for item in artifact["abi"])
    if variants != {(i, n) for i in range(methods) for n in range(4)}:
        raise ValueError(f"{name}: missing one or more generator variants: {variants}")
    return data


def encode(path, data):
    content = canonical(data) + b"\n"
    with path.open("wb") as f, gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as compressed:
        compressed.write(content)
    return {
        "root_cases": len(data["cases"]),
        "sha256": digest(content),
        "original_sources": dict(sorted(Counter(x["source"] for x in data["original"]).items())),
        "disagreements": sum(bool(x["differences"]) for x in data["original"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("projects", nargs="*")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    files = args.projects or sorted(p.stem for p in args.captures.glob("*.json"))
    index = {}
    for name in files:
        raw_image = (args.captures / (name + ".json")).read_bytes()
        image = json.loads(raw_image)
        captured = record(name, image, args.captures / (name + ".log"))
        captured["artifactSHA256"] = digest(raw_image)
        index[name] = encode(args.output / (name + ".json.gz"), captured)
        print(name, index[name]["root_cases"], index[name]["disagreements"], flush=True)
    (args.output / "index.json").write_text(json.dumps(index, indent=2, sort_keys=True) + "\n")
