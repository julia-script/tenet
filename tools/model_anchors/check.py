#!/usr/bin/env python3
"""Verify baseline coverage and replay every generated input, including precise source divergences."""

import gzip
import json
from pathlib import Path
import runpy
import sys

from eth_hash.auto import keccak
from instrument import BASE
from record import GeneratedCorpus, compare_tree
from anchor_observations import canonical, digest

ROOT = Path(__file__).resolve().parents[2]
replay = runpy.run_path(str(ROOT / "tools/replay-anchors"))["replay"]


def check_comparison(data, i, actual, oracle):
    original = data["original"][i]
    diff, prior, nested = compare_tree(oracle, original["outcome"], original["callbacks"], actual)
    if (diff, prior, nested) != (
        original["differences"],
        original["cancunPriorLogs"],
        original["cancunCallbackPriorLogs"],
    ):
        raise ValueError(f"{data['project']} sample {i}: original/Cancun comparison changed")


def check(suite):
    legacy = json.loads((suite.parent / "index.json").read_text())
    index = json.loads((suite / "index.json").read_text())
    if set(legacy) != set(index) or set(index) != {p.name[:-8] for p in suite.glob("*.json.gz")}:
        raise ValueError("generated cases do not cover every baseline project")
    cases = differences = 0
    for project, stats in index.items():
        path = suite / (project + ".json.gz")
        data = json.loads(gzip.decompress(path.read_bytes()))
        baseline = json.loads(gzip.decompress((suite.parent / path.name).read_bytes()))
        if data["generator"] != BASE or (data["runtime"], data["creation"]) != (
            baseline["runtime"],
            baseline["creation"],
        ):
            raise ValueError(f"{project}: unexpected compiler revision or bytecode")
        original = data["original"]
        count = len(data["cases"])
        if len(original) != count or count != stats["root_cases"]:
            raise ValueError(f"{project}: incomplete original case inventory")
        phases = {item["source"] for item in original}
        expected = {"prepare", "testMethod"}
        if data["storageLayout"]["storage"] or data["storageLayout"].get("transientStorage"):
            expected.update(("modelCases", "modelDispatch"))
        if not expected <= phases:
            raise ValueError(f"{project}: generator omitted")
        signatures = [x for x in data["abi"] if x["type"] in ("function", "receive")]
        samples = {(x["methodIndex"], x["variant"]) for x in original if x["source"] == "testMethod"}
        if samples != {(i, n) for i in range(len(signatures)) for n in range(4)}:
            raise ValueError(f"{project}: missing generator sample")
        states = data["logicalStates"]
        if set(states) != {x["state"] for x in original if x["state"] is not None}:
            raise ValueError(f"{project}: missing or unused source state")
        for sample in original:
            if (sample["state"] is None) != (sample["source"] == "prepare"):
                raise ValueError(f"{project}: missing typed state for {sample['method']}")
        for key, term in states.items():
            if digest(canonical(term)) != key:
                raise ValueError(f"{project}: source term digest differs")
            if "nodes" in term:
                for n, node in enumerate(term["nodes"]):
                    if not (
                        isinstance(node, str)
                        or (len(node) == 2 and all(type(i) is int and 0 <= i < n for i in node))
                    ):
                        raise ValueError(f"{project}: invalid closed datum")
        for slot, (key, base) in data["mappingPreimages"].items():
            preimage = int(key, 16).to_bytes(32, "big") + int(base, 16).to_bytes(32, "big")
            if int.from_bytes(keccak(preimage), "big") != int(slot, 16):
                raise ValueError(f"{project}: invalid key/slot witness")
        replay(path, stats, GeneratedCorpus, check_comparison)
        affected = sum(bool(row["differences"]) for row in original)
        if affected != stats["disagreements"]:
            raise ValueError(f"{project}: original source disagreement inventory changed")
        cases += count
        differences += affected
    print(
        f"{len(index)} pinned projects, {cases} generated roots replayed, "
        f"{differences} original/Cancun differences reproduced"
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tools/fixtures/anchors/generated")
