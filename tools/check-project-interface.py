#!/usr/bin/env python3
"""Compare headers from ordinary checked builds to solc's ABI and storage layout."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

from refinement_anchors import read, replay

ROOT = Path(__file__).resolve().parents[1]
JOURNAL = runpy.run_path(str(ROOT / "tools/check-event-refinement.py"))["SOLIDITY"]
SOURCES = {
    "Register": ("examples/register/register.tenet", """
        uint256 private value; uint256 private previous;
        constructor() {}
        function advance(uint256 delta) external {}
        function credit() external payable {}
        function current() external view returns (uint256) {return value;}
        function last() external view returns (uint256) {return previous;}
    """),
    "Journal": ("examples/event-history/journal.tenet", """
        uint256 private value;
        event Changed(uint256 indexed previous, uint256 current, uint256 indexed increment,
            uint256 total, uint256 indexed payment);
        event Checkpoint();
        function record(uint256 delta) external payable {}
        function checkpoint() external {}
    """),
    "Ledger": ("tools/fixtures/checked-map-write.tenet", """
        uint256 private previous;
        mapping(address => uint256) private deposits;
        mapping(address => uint256) private refunds;
        event Credited(address indexed who, uint256 previous, uint256 current);
        error TooLarge(uint256 limit, uint256 actual);
        function bump(uint256 delta) external returns (uint256) {return delta;}
    """),
}


def compile_interfaces(solc):
    sources = {name + ".sol": {"content": "pragma solidity 0.8.30; contract " + name + "{" + body + "}"}
               for name, (_, body) in SOURCES.items()}
    request = {"language": "Solidity", "sources": sources, "settings": {"evmVersion": "cancun",
               "outputSelection": {"*": {"*": ["abi", "storageLayout"]}}}}
    with tempfile.TemporaryFile(mode="w+") as stream:
        subprocess.run([solc, "--standard-json"], input=json.dumps(request), text=True, stdout=stream, check=True)
        stream.seek(0)
        output = stream.read()
    result = json.loads(output[output.index("{"):])
    assert not any(item["severity"] == "error" for item in result.get("errors", [])), result
    return result["contracts"]


def abi(items):
    def parameter(field):
        return {key: value for key, value in field.items() if key != "internalType"}
    normalized = []
    for item in items:
        item = dict(item)
        for key in ("inputs", "outputs"):
            if key in item:
                item[key] = [parameter(p) for p in item[key]]
        normalized.append(item)
    return sorted(normalized, key=lambda item: (item["type"], item.get("name", "")))


def check(tenet, solc, anchors, work):
    oracle = compile_interfaces(solc)
    for name, (path, _) in SOURCES.items():
        directory = work / name
        directory.mkdir()
        source = directory / "contract.tenet"
        shutil.copyfile(ROOT / path, source)
        if name == "Ledger":
            source.write_text(source.read_text().replace("contract Ledger:",
                "error TooLarge{limit: U256, actual: U256}\n\ncontract Ledger:"))
        (directory / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./contract.tenet as Subject\n")
        (directory / "PROOF.tenet").write_text("import Base\nimport ./LAWS.tenet as Laws\n")
        subprocess.run([tenet, "build", "-o", "artifact.json"], cwd=directory, check=True,
                       env={"PATH": "/nonexistent", "HOME": str(directory)}, timeout=120)
        artifact = json.loads((directory / "artifact.json").read_bytes())
        assert artifact["manifest"]["backend"] == "checked-book"
        assert artifact["manifest"]["executionTheorems"] == []
        assert ("physical EVM" in " ".join(artifact["manifest"]["assumptions"])) == (name == "Ledger")
        standard = oracle[name + ".sol"][name]
        assert abi(artifact["abi"]) == abi(standard["abi"]), (name, artifact["abi"], standard["abi"])
        ref_layout = standard["storageLayout"]
        layout = artifact["storageLayout"]
        assert layout["storage"] == [{key: field[key] for key in ("label", "slot", "offset", "type")}
                                     for field in ref_layout["storage"]]
        assert layout["types"] == ref_layout["types"]
        if name in ("Register", "Journal"):
            case = "register" if name == "Register" else "event-history"
            init, runtime = (bytes.fromhex(artifact[key][2:]) for key in ("bytecode", "deployedBytecode"))
            for folder in (anchors, anchors / "generated"):
                corpus = read(case, folder / (case + ".json.gz"))
                refs = [JOURNAL] if name == "Journal" and JOURNAL[0] in corpus["blobs"] else []
                assert not replay(case, corpus, init, runtime, refs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "solc", "anchors"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(args.tenet.resolve(), args.solc.resolve(), args.anchors.resolve(), Path(tmp))
    print("Three normal native builds matched solc's ABI and layout; Register and Journal replayed both frozen cohorts")
