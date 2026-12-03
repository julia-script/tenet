#!/usr/bin/env python3
"""Build the frozen ERC-20 and replay the pinned OpenZeppelin account transitions on Cancun."""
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

SOURCE = "2c59131716b4916ff3ed8cc724806ee30c80f79dca1006c9ff50d2787a6247d6"
CORPUS = "b3e2abdaaf605c8f055077f98e6b3a45bf65df7cc46e78eac1784ee93e8013db"
mapping_paths = runpy.run_path(str(HERE.parent / "check-uniform-anchors.py"))["mapping_paths"]
short_string = runpy.run_path(str(HERE / "check.py"))["short_string"]
verify = runpy.run_path(str(HERE.parent / "check-scalar-refinement.py"))["verify"]


def project_storage(corpus):
    maps = {2: 1, 3: 2}
    original = mapping_paths(corpus, maps, {2: 0, 3: 1})
    physical = {logical: address for address, logical in mapping_paths(corpus, maps).items()}
    (contract,) = {case["address"] for case in corpus["cases"]}
    code = bytes.fromhex(corpus["blobs"][corpus["runtime"]])
    offsets = corpus["projectedScalars"]["0"]["immutableOffsets"]
    assert offsets and all(0 <= offset <= len(code) - 32 for offset in offsets)
    (owner,) = {int.from_bytes(code[offset:offset + 32], "big") for offset in offsets}
    assert owner == int(corpus["cases"][0]["sender"], 16) and owner < 2**160
    assert corpus["projectedScalars"]["1"] == {"bits": 256, "slot": 2}
    metadata = {3: short_string("My Token"), 4: short_string("MTKN")}

    def project(allocation):
        if contract not in allocation:
            return
        account = allocation[contract]
        slots = {int(k, 16): v for k, v in account.pop("storage", {}).items()}
        result = {}
        if "code" in account:
            result["0x0"] = hex(owner)
            for slot, value in metadata.items():
                assert int(slots.pop(slot), 16) == value
        for slot, value in slots.items():
            target = 1 if slot == 2 else physical[original[slot]]
            assert hex(target) not in result
            result[hex(target)] = value
        if result:
            account["storage"] = result
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.read_bytes()
    assert hashlib.sha256(source).hexdigest() == SOURCE
    packed = (HERE / "openzeppelin.json.gz").read_bytes()
    assert hashlib.sha256(packed).hexdigest() == CORPUS
    corpus = json.loads(gzip.decompress(packed))
    assert len(corpus["cases"]) == 40 and corpus["tenet_source_sha256"] == SOURCE
    storage = project_storage(corpus)
    tool = args.tenet.resolve()
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        env = {"HOME": folder, "PATH": "/nonexistent", "TENET_BENDTT": verifier}
        path = root / "token.tenet"
        path.write_bytes(source)
        (root / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./token.tenet as T\n")
        proof = root / "PROOF.tenet"
        proof.write_text("import Base\nimport ./LAWS.tenet as L\n")
        subprocess.run([tool, "build", "--release", proof, "-o", args.output.resolve()], env=env, check=True)
        result = json.loads(args.output.read_bytes())
        assert result["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        rows = result["storageLayout"]["storage"]
        assert [(r["slot"], r["offset"], r["type"]) for r in rows] == [
            ("0", 0, "t_address"), ("1", 0, "t_uint256"),
            ("2", 0, "t_mapping(t_address,t_uint256)"), ("3", 0, "t_mapping(t_address,t_mapping(t_address,t_uint256))")]
        c, r = [bytes.fromhex(result[k][2:]) for k in ("bytecode", "deployedBytecode")]
        mismatch = replay("OpenZeppelin ERC20", corpus, c, r, storage_projection=storage)
        assert not mismatch, [corpus["labels"][i] for i in mismatch]

        # Exchange the equal-typed balance and amount in the frozen custom error.
        changed = source.replace(b"ERC20InsufficientBalance{src,have,n}", b"ERC20InsufficientBalance{src,n,have}", 1)
        assert changed != source
        book = root / "original.bendtt"
        subprocess.run([tool, "prove", "--verdict", path, "-o", book], env=env, check=True)
        path.write_bytes(changed)
        mutant_book, mutant_image = root / "changed.bendtt", root / "changed.json"
        subprocess.run([tool, "prove", "--verdict", path, "-o", mutant_book], env=env, check=True)
        subprocess.run([tool, "lower-book", mutant_book, "-o", mutant_image], env=env, check=True)
        wrong = json.loads(mutant_image.read_bytes())
        mc, mr = [bytes.fromhex(wrong[k][2:]) for k in ("bytecode", "deployedBytecode")]
        mismatch = replay("OpenZeppelin ERC20", corpus, mc, mr, storage_projection=storage)
        assert corpus["labels"].index("insufficient balance") in mismatch
        verify(tool, book, root, mc, mr, False)
    print("Matched all 40 OpenZeppelin Cancun frames and rejected the changed error data.")


if __name__ == "__main__":
    main()
