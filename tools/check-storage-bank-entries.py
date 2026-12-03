"""Replay original frozen source entries with separate persistent and transient storage."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
SCHEMAS = [
    ("map-records", "positions.tenet", "Positions", ["256:256"]),
    ("deep-maps", "registry.tenet", "Registry", ["160:256:256"]),
    ("map-values", "values.tenet", "Values", ["160", "256", "256", "160:256"]),
    ("word-keys", "keys.tenet", "KeyBooks", ["256", "256", "160:256", "256:160"]),
    ("signed-map-keys", "sides.tenet", "Sides", ["256:1", "1:256"]),
    ("bytes32", "digest.tenet", "Digest", ["slot:0:256"]),
    ("signed", "order.tenet", "Order", ["slot:0:256"]),
    ("nominal-transient", "main.tenet", "Scratch",
     ["slot:0:256:Bytes32", "slot:1:256:I256", "transient:0:256:Bytes32", "transient:1:256:I256"]),
    ("transient", "scratch.tenet", "Scratch", ["transient:0:256", "slot:0:256"]),
]

SOLIDITY_LAYOUTS = [
    ("records", "ledger.tenet", "Ledger", 4, []),
    ("nominal-storage", "main.tenet", "Book", 3, []),
    ("packed-fields", "main.tenet", "Settings", 6, ["--transient-member", "5:0:0:t_bool"]),
]

SOURCE_HASHES = {
    "map-records": "5a6b48cd4fffc125a0df4e765bd74eab8f7c696a6702a0421dd7bd7cd07925bb",
    "deep-maps": "5c4a6efb458aa85dfa2f62f6e9feb0a5806a5762eaa080501d3c14c253d715d6",
    "map-values": "b294d15b58af25fe4b01e277902663c2f2cf639897d06f4c9b9b810bdfe0c28a",
    "records": "5242368f2d893f94958c05686ee7425e05cceb34d724f91828784fb9f72894eb",
    "nominal-storage": "3345388d4867b6b9920729696addcb2451984747b8b35fc46af62f111e391749",
    "packed-fields": "605458a133444d6fada26f613feb9b5e9c5ce81da23d68aef66ec5a5214e2e97",
    "signed-map-keys": "290deaba1a968e05b9d9730b002aacee1c80ce9596ede8995b5e458658234ba3",
    "word-keys": "f06bf3b77fdc0e1fc65ea070b894747c5c4f934903ee67c348ad970fa2aac7f1",
    "transient": "fb393cd3a356bc465851858255ceba9dea6d558faf11beca59e0a4b784bf5b8b",
    "nominal-transient": "7e4843fbdf1e395bd2771b6e74e85ee45f476da09e124c21c66e56841d458977",
    "bytes32": "6a28ac0bb0deaeffc4758d3d1dbbc0d89f116a52fb6715c1b56a5cb2fdf9d1f8",
    "signed": "6581af9d35189ec80fcde660cf714ded5ecccd3a93b3c45a2512d14e20887b79",
}


def check_calls(tenet, source, folder, state, tests, terms):
    from eth_hash.auto import keccak
    data, word, app = (terms[k] for k in ("data", "word", "applications"))
    book = folder / f"{state}.bendtt"
    subprocess.run([tenet, "prove", "--verdict", source, "-o", book], check=True)
    env = data("chain_3a_Env", word(1,160), word(0,256), word(0,256), word(1,256),
               word(2,160), word(1,256), data("False"))
    pool = terms["BytePool"]()
    with book.open("a") as out:
        for label, signature, args, initial, final, returned in tests:
            raw = keccak(signature.encode())[:4] + b"".join(arg.to_bytes(32, "big") for arg in args)
            actual = app("observed__entry", initial, word(0,256), env, pool.bytes(raw))
            expected = data("trace_3a_Over", final, pool.bytes(returned))
            pool.flush(out)
            out.write(f"{label} : {{{actual} == {expected} : (trace_3a_Run -{state})}} = {{==}}\n")
    subprocess.run([tenet, "kernel", book], check=True)


def four_levels(tenet, folder, terms):
    from uniform_map_values import trie
    data, word, app = (terms[k] for k in ("data", "word", "applications"))
    widths = [160, 256, 256, 1]
    keys = (11, 2**165 + 9, 2**238 + 33, 1)
    signed = 2**256 - 7
    typed = trie([(keys, signed)], widths, "I256", word, terms["natural"], data, app)
    populated = data("Four", typed)
    empty = "empty__state"
    save = "remember(address,uint256,bytes32,bool,int256)"
    read = "recall(address,uint256,bytes32,bool)"
    check_calls(tenet, TOOLS / "fixtures/four-map-keys.tenet", folder, "Four", [
        ("Insert", save, (*keys, signed), empty, populated, b""),
        ("Read", read, keys, populated, populated, signed.to_bytes(32, "big")),
        ("Other", read, (*keys[:-1], 0), populated, populated, bytes(32)),
        ("Delete", save, (*keys, 0), populated, empty, b""),
    ], terms)


def record_deletion(tenet, folder, terms, schema):
    from uniform_map_values import checked_leaves, trie
    data, word, app = (terms[k] for k in ("data", "word", "applications"))
    widths = [256, 256]
    kind = checked_leaves(schema, {0: 2}, {0: 0}, {0: widths})[0]
    keys = (17, 2**250 + 3)
    sibling = (17, 2**251 + 3)
    def state(cells):
        leaves = [(keys, cells), (sibling, {1: 23})]
        return data("Positions", trie(leaves, widths, kind, word, terms["natural"], data, app))
    full = state({0: 51 + (1 << 160), 1: 17})
    flags = state({0: 51 + (1 << 160)})
    active = state({0: 1 << 160})
    pruned = state({})
    check_calls(tenet, TOOLS.parent / "examples/map-records/positions.tenet", folder, "Positions", [
        ("ClearAmount", "set_amount(uint256,bytes32,uint256)", (*keys, 0), full, flags, b""),
        ("ClearOwner", "set_owner(uint256,bytes32,address)", (*keys, 0), flags, active, b""),
        ("ClearLast", "set_open(uint256,bytes32,bool)", (*keys, 0), active, pruned, b""),
        ("Neighbor", "amount(uint256,bytes32)", sibling, pruned, pruned, (23).to_bytes(32, "big")),
    ], terms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    terms = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
    data, word = terms["data"], terms["word"]
    roots = 0
    projects = []
    for name, filename, state, schema in SCHEMAS:
        options = []
        for i, item in enumerate(schema):
            parts = item.split(":")
            if parts[0].isdigit():
                options.extend(["--mapping", f"{i}:{len(parts)}", "--keys", f"{i}:{item}"])
            else:
                options.extend(["--scalar", f"{i}:{item}"])
        if name in ("map-values", "deep-maps", "map-records"):
            options.extend(["--mapping-layout", args.anchors / "generated" / (name + ".json.gz")])
        projects.append((name, filename, state, len(schema), options))
    for name, filename, state, count, extra in SOLIDITY_LAYOUTS:
        layout = args.anchors / "generated" / (name + ".json.gz")
        projects.append((name, filename, state, count, ["--solidity-layout", layout, *extra]))

    for project, filename, state, count, options in projects:
        source = TOOLS.parent / "examples" / project / filename
        if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_HASHES[project]:
            raise ValueError(f"{project} differs from its original frozen source")
        corpora = []
        for folder in [args.anchors, args.anchors / "generated"]:
            index = json.loads((folder / "index.json").read_text())[project]
            corpus = folder / (project + ".json.gz")
            if hashlib.sha256(gzip.decompress(corpus.read_bytes())).hexdigest() != index["sha256"]:
                raise ValueError(f"incorrect frozen {project} corpus in {folder}")
            roots += index["root_cases"]
            corpora.append(corpus)
        for corpus in corpora:
            subprocess.run([sys.executable, TOOLS / "check-uniform-anchors.py", "--tenet", tenet,
                            "--corpus", corpus, "--source", source, "--state", state,
                            "--fields", str(count), "--check-negative", *options], check=True)

    # The initial transaction clears the entire transient bank, while an
    # ordinary call observes whatever transient values its caller supplied.
    with tempfile.TemporaryDirectory() as temp:
        four_levels(tenet, Path(temp), terms)
        record_schema = args.anchors / "generated/map-records.json.gz"
        record_deletion(tenet, Path(temp), terms, json.loads(gzip.decompress(record_schema.read_bytes()))["storageLayout"])
        book = Path(temp) / "scratch.bendtt"
        source = TOOLS.parent / "examples/transient/scratch.tenet"
        subprocess.run([tenet, "prove", "--verdict", source, "-o", book], check=True)
        field = lambda n: data("access_3a_TransientSlot", word(n, 256))
        before = data("Scratch", field(31), word(47, 256))
        after = data("Scratch", field(0), word(47, 256))
        with book.open("a") as out:
            out.write(f"BankReset : {{(clear__transient {before}) == {after} : Scratch}} = {{==}}\n")
        subprocess.run([tenet, "kernel", book], check=True)
        with book.open("a") as out:
            out.write(f"BankLeak : {{(clear__transient {before}) == {before} : Scratch}} = {{==}}\n")
        bad = subprocess.run([tenet, "kernel", book], text=True, capture_output=True)
        if bad.returncode != 1 or "native type check rejected BankLeak" not in bad.stderr:
            raise ValueError("stale transient value unexpectedly survived a transaction boundary")
        original = (TOOLS.parent / "examples/nominal-transient/main.tenet").read_text()
        wrong = Path(temp) / "swapped.tenet"
        wrong.write_text(original.replace("self.digest := hash", "self.digest := amount", 1)
                         .replace("self.delta := amount", "self.delta := hash", 1))
        rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
        if rejected.returncode != 1 or "native type check rejected action.capture" not in rejected.stderr:
            raise ValueError("exchange of nominal signed and fixed-bytes operands must fail type checking")
        for name, old, new, action in [
            ("word-keys/keys.tenet", "self.digests[digest]", "self.digests[index]", "mark"),
            ("signed-map-keys/sides.tenet", "self.numbers[index][side]", "self.numbers[side][index]", "put"),
        ]:
            text = (TOOLS.parent / "examples" / name).read_text()
            wrong.write_text(text.replace(old, new, 1))
            rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
            if rejected.returncode != 1 or f"native type check rejected action.{action}" not in rejected.stderr:
                raise ValueError(f"wrong key representation in {action} was accepted")
        original = (TOOLS.parent / "examples/map-values/values.tenet").read_text()
        wrong.write_text(original.replace("self.digests[index] := digest", "self.digests[index] := delta")
                         .replace("self.deltas[account][tag] := delta", "self.deltas[account][tag] := digest"))
        rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
        if rejected.returncode != 1 or "native type check rejected action.save" not in rejected.stderr:
            raise ValueError("exchanging bytes32 and signed map values must fail type checking")
        source = (TOOLS.parent / "examples/map-records/positions.tenet").read_text()
        for old, new, diagnostic in [
            ("[index][tag].amount := amount", "[index][tag].digest := amount", "native type check rejected action.set_amount"),
            ("[index][tag].owner := owner", "[index][tag].absent := owner", "unbound contract expression"),
            ("[index][tag].owner := owner", ".owner[index][tag] := owner", "invalid contract declaration"),
        ]:
            wrong.write_text(source.replace(old, new, 1))
            rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
            if rejected.returncode != 1 or diagnostic not in rejected.stderr:
                raise ValueError("incorrect record mapping component was accepted")
        ledger = (TOOLS.parent / "examples/records/ledger.tenet").read_text()
        # Two fields with the same record type must keep separate storage.
        # Prove a nonzero, non-default sibling survives reconstruction.
        record_book = Path(temp) / "ledger.bendtt"
        subprocess.run([tenet, "prove", "--verdict", TOOLS.parent / "examples/records/ledger.tenet",
                        "-o", record_book], check=True)
        flag, off = data("True"), data("False")
        current = data("Position", word(17, 256), word(18, 160), off)
        previous = data("Position", word(25, 256), word(26, 160), off)
        initial = data("Ledger", flag, current, off, previous)
        changed = data("Position", word(17, 256), word(18, 160), flag)
        target = data("Ledger", flag, changed, off, previous)
        update = terms["applications"]("Ledger.write.current.live", flag, initial)
        with record_book.open("a") as out:
            out.write(f"OneMember : {{{update} == {target} : Ledger}} = {{==}}\n")
        subprocess.run([tenet, "kernel", record_book], check=True)
        wrong_branch = data("Ledger", flag, current, off, changed)
        with record_book.open("a") as out:
            out.write(f"OtherRecord : {{{update} == {wrong_branch} : Ledger}} = {{==}}\n")
        rejected = subprocess.run([tenet, "kernel", record_book], capture_output=True, text=True)
        if rejected.returncode != 1 or "native type check rejected OtherRecord" not in rejected.stderr:
            raise ValueError("a record update altered the wrong outer field")

        for changed, diagnostic in [
            (ledger.replace("self.current.owner := owner", "self.current.owner := live")
                   .replace("self.current.live := live", "self.current.live := owner"), "rejected action.update"),
            (ledger.replace("self.current.live := live", "self.current.missing := live"), "unbound contract expression"),
        ]:
            wrong.write_text(changed)
            rejected = subprocess.run([tenet, "prove", "--check-only", wrong], capture_output=True, text=True)
            if rejected.returncode != 1 or diagnostic not in rejected.stderr:
                raise ValueError("ill-typed record member update passed unexpectedly")
    print(f"Verified {len(projects)} of the 48 frozen projects in this storage slice across {roots} original and generated roots.")


if __name__ == "__main__":
    main()
