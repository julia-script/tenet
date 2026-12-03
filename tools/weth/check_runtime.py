#!/usr/bin/env python3
"""Check the release image of the exact frozen WETH9 against the independent ds-weth suite."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from refinement_anchors import replay
from execution_manifest import verify_executions
from eth.vm.message import Message
from eth_hash.auto import keccak

FROZEN = runpy.run_path(str(HERE / "check_laws.py"))["FROZEN"]
reference = runpy.run_path(str(HERE / "check.py"))
terms = runpy.run_path(str(HERE.parent / "check-uniform-anchors.py"))
scalar = runpy.run_path(str(HERE.parent / "check-scalar-refinement.py"))


def project_storage(corpus):
    mapping = {0: 1, 1: 2}
    source = terms["mapping_paths"](corpus, mapping, {0: 3, 1: 4})
    image = terms["mapping_paths"](corpus, mapping)
    slots = {key: slot for slot, key in image.items()}
    constants = {0: reference["short_string"]("Wrapped Ether"), 1: reference["short_string"]("WETH"), 2: 18}
    (contract,) = {case["address"] for case in corpus["cases"]}

    def project(allocation):
        account = allocation.get(contract, {})
        raw = account.pop("storage", {})
        converted = {}
        for slot, value in raw.items():
            n = int(slot, 16)
            if n in constants:
                assert int(value, 16) == constants[n], (slot, value)
                continue
            key = hex(slots[source[n]])
            assert key not in converted
            converted[key] = value
        if converted:
            account["storage"] = converted
    return project


def self_transfers(artifact, balance_slot, allowance_slot):
    deploy = runpy.run_path(str(HERE.parent / "check-cli.py"))["deploy_cancun"]
    def word(value):
        return value.to_bytes(32, "big")
    def slot(key, base):
        return int.from_bytes(keccak(word(key) + word(base)), "big")
    owner = 0xabcd
    agent = 0x12345
    outputs = []
    for delegated, funds, limit, amount in (
        (False, 17, 0, 17), (False, 17, 0, 18),
        (True, 17, 9, 7), (True, 17, 9, 10), (True, 5, 9, 7),
        (True, 17, (1 << 256)-1, 7), (True, 0, 0, 0),
    ):
        state, token, _, ctx, vm, code = deploy(artifact, reject_trailing=False)
        sender = agent if delegated else owner
        credit, allowance = slot(owner, balance_slot), slot(agent, slot(owner, allowance_slot))
        state.set_storage(token, credit, funds)
        state.set_storage(token, allowance, limit)
        calldata = (keccak(b"transferFrom(address,address,uint256)")[:4] + word(owner) if delegated
                    else keccak(b"transfer(address,uint256)")[:4]) + word(owner) + word(amount)
        result = vm.apply_message(state, Message(5_000_000, token, sender.to_bytes(20, "big"), 0, calldata, code), ctx)
        failed = funds < amount or (delegated and limit < amount)
        remaining = limit-amount if delegated and not failed and limit != (1 << 256)-1 else limit
        event = (token, (int.from_bytes(keccak(b"Transfer(address,address,uint256)"), "big"), owner, owner), word(amount))
        obs = (result.is_error, result.output, result.get_log_entries(),
               state.get_storage(token, credit), state.get_storage(token, allowance))
        assert obs == (failed, b"" if failed else word(1), () if failed else (event,), funds, remaining)
        outputs.append(obs)
    return outputs


def check_law_sources(artifact, sources):
    theorem = next(t for t in artifact["manifest"]["executionTheorems"] if t["family"] == "receipts")
    for law in theorem["laws"]:
        name = law["name"].split("_3a_")[-1].removeprefix("ensures.")
        method = name.split(".")[0]
        span = sources[law["module"]][law["start"]:law["end"]]
        assert f"W.WrappedEther.{method}(".encode() in span, (name, span)
        starts = b"begins Resume{" if name == "withdraw.resume" else b"begins Call{"
        assert starts in span and span.count(b"begins ") == 1, (name, span)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--upstream-harness", type=Path, help="WETH9Test.json from the pinned ds-weth checkout")
    args = parser.parse_args()
    frozen = args.source.read_bytes()
    assert hashlib.sha256(frozen).hexdigest() == FROZEN
    corpus_bytes = (HERE / "ds-weth9.json.gz").read_bytes()
    assert hashlib.sha256(corpus_bytes).hexdigest() == "20aed024252b59be6e6ece44ee2e9ceaefcd8c64f21985f90405fae775864d52"
    corpus = json.loads(gzip.decompress(corpus_bytes))
    assert len(corpus["cases"]) == 30 and sum(len(c["children"]) for c in corpus["cases"]) == 4
    storage = project_storage(corpus)
    tool = args.tenet.resolve()
    receipts = runpy.run_path(str(HERE / "check-receipts.py"))
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        receipts["stage_project"](root, *receipts["sources"]())
        assert (root / "weth.tenet").read_bytes() == frozen
        laws = (root / "LAWS.tenet").read_bytes()
        assert hashlib.sha256(laws).hexdigest() == "6326c4065df091f43548ad69d43ac477256f4faf33849844f859ae4f5b579a69"
        proof = root / "PROOF.tenet"
        book, output = root / "weth.bendtt", root / "release.json"
        env = {"PATH": "/nonexistent", "HOME": directory, "TENET_BENDTT": verifier}
        native = root / "native.json"
        subprocess.run([tool, "build", proof, "-o", native], cwd=root,
                       env=dict(env, TENET_BENDTT="/absent/bendtt", TENET_BEND="/absent/bend"), check=True, timeout=600)
        subprocess.run([tool, "build", "--release", proof, "-o", output], cwd=root, env=env, check=True, timeout=1200)
        subprocess.run([tool, "prove", "--verdict", proof, "-o", book], cwd=root, env=env, check=True, timeout=1200)
        artifact = json.loads(output.read_bytes())
        assert artifact["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        fast = json.loads(native.read_bytes())
        assert fast["manifest"]["kernels"] == ["silk"]
        fast["manifest"]["kernels"] = artifact["manifest"]["kernels"]
        assert fast == artifact
        assert artifact["manifest"]["lawsFileSha256"] == hashlib.sha256(laws).hexdigest()
        assert artifact["manifest"]["unsafe"] == []
        methods = ("name", "symbol", "decimals", "totalSupply", "balanceOf", "allowance", "receive", "fallback", "deposit",
                   "withdraw.open", "withdraw.resume", "approve", "transfer", "transferFrom")
        sources = [(root / name).read_bytes() for name in artifact["sourceUris"]]
        check_law_sources(artifact, sources)
        verify_executions(artifact, book.read_bytes(), sources, {
            "execution.observations": ("observations", ["solvent"]),
            "execution.stretches": ("receipts", ["ensures." + method for method in methods]),
        }, receipt_table="receipts.local")
        creation, runtime = (bytes.fromhex(artifact[key][2:]) for key in ("bytecode", "deployedBytecode"))
        assert creation.endswith(runtime)
        def differences(cases, candidate):
            init = creation[:-len(runtime)] + candidate
            return replay("weth", corpus | {"cases": cases}, init, candidate, nested=True,
                          fixed_gas=True, storage_projection=storage)
        assert not differences(corpus["cases"], runtime)
        original = {"bytecode": "0x" + corpus["blobs"][corpus["creation"]],
                    "deployedBytecode": "0x" + corpus["blobs"][corpus["runtime"]]}
        assert self_transfers(artifact, 0, 1) == self_transfers(original, 3, 4)
        deploy = runpy.run_path(str(HERE / "check_constructors.py"))["deploy"]
        for tail in (b"", b"\xff", bytes(range(35))):
            for value in (0, 1):
                assert deploy(artifact, tail, value)[0] == deploy(original, tail, value)[0] == bool(value)
        strict_creation = runpy.run_path(str(HERE.parent / "check-send-refinement.py"))["install"](runtime)
        scalar["verify"](tool, book, root, strict_creation, runtime, False)
        if args.upstream_harness:
            subprocess.run([sys.executable, HERE.parents[1] / "spike/s2/suites/weth/run.py",
                            output, args.upstream_harness.resolve()], check=True)
        # Change just the conjunction feeding each action's conditional JUMPI.
        # A direct transfer and an unlimited delegated transfer distinguish OR.
        ops = list(scalar["instructions"](runtime))
        choices = [pc for i, (pc, op, _) in enumerate(ops) if op == 0x16 and i+7 < len(ops)
                   and ops[i+2][1] == 0x52 and 0x60 <= ops[i+3][1] <= 0x7f
                   and [x[1] for x in ops[i+4:i+8]] == [0x51, 0x15, 0x61, 0x57]]
        assert len(choices) == 2
        for pc, label in zip(choices, ("direct transfer", "delegated unlimited transfer")):
            mutant = runtime[:pc] + b"\x17" + runtime[pc+1:]
            scalar["verify"](tool, book, root, creation[:-len(runtime)]+mutant, mutant, False)
            case = corpus["cases"][corpus["labels"].index(label)]
            assert differences([case], mutant) == [0], label
    print("The complete WETH9 release matched all 30 original frames, including four child frames; both changed allowance branches were refuted.")


if __name__ == "__main__":
    main()
