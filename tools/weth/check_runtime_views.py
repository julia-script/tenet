#!/usr/bin/env python3
"""Build the original metadata and supply declarations and replay them in Cancun."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

from eth.vm.message import Message
from eth_hash.auto import keccak

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
FROZEN = runpy.run_path(str(HERE / "check_laws.py"))["FROZEN"]
cancun = runpy.run_path(str(HERE.parent / "check-cli.py"))
verify = runpy.run_path(str(HERE.parent / "check-scalar-refinement.py"))["verify"]
encoded_string = runpy.run_path(str(HERE.parent / "check-token-metadata.py"))["encoded_string"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    frozen = args.source.read_bytes()
    assert hashlib.sha256(frozen).hexdigest() == FROZEN
    names = ("name", "symbol", "decimals", "totalSupply")
    methods = re.findall(r'^  view (?:name|symbol|decimals|totalSupply)\(\).*$', frozen.decode(), re.M)
    assert len(methods) == len(names)
    policy = re.search(r'^@abi\(.*\)$', frozen.decode(), re.M).group()
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "weth.tenet").write_text("import Base\n" + policy + "\ncontract WrappedEther:\n" + "\n".join(methods) + "\n")
        (root / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./weth.tenet as W\n")
        proof = root / "PROOF.tenet"
        proof.write_text("import Base\nimport ./LAWS.tenet as L\n")
        book, output = root / "source.bendtt", root / "release.json"
        subprocess.run([tool, "build", "--release", proof, "-o", output], check=True)
        subprocess.run([tool, "prove", "--verdict", proof, "-o", book], check=True)
        artifact = json.loads(output.read_text())
        assert artifact["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        interface = {f["name"]: f["outputs"][0]["type"] for f in artifact["abi"] if f["type"] == "function"}
        assert interface == dict(zip(names, ("string", "string", "uint8", "uint256")))
        state, account, sender, tx, vm, code = cancun["deploy_cancun"](artifact, reject_trailing=False)
        state.set_balance(sender, 1)
        for balance in (0, 17, 2**198 + 13):
            state.set_balance(account, balance)
            values = (encoded_string("Wrapped Ether"), encoded_string("WETH"), (18).to_bytes(32, "big"), balance.to_bytes(32, "big"))
            for name, expected in zip(names, values):
                for tail in (b"", b"\xa5"):
                    data = keccak((name + "()").encode())[:4] + tail
                    for value, static in ((0, False), (0, True), (1, False)):
                        result = vm.apply_message(state, Message(800_000, account, sender, value, data, code, is_static=static), tx)
                        assert result.is_error == bool(value) and result.output == (b"" if value else expected)
                        assert not result.get_log_entries()
        creation = bytes.fromhex(artifact["bytecode"][2:])
        assert creation.endswith(code)
        for old, new in ((b"Wrapped Ether", b"Wrapped Etheq"), (b"WETH", b"WETh")):
            assert code.count(old) == 1
            changed = code.replace(old, new)
            verify(tool, book, root, creation[:-len(code)] + changed, changed, False)
    print("Checked 72 Cancun metadata and live-balance calls and rejected two changed ABI strings.")


if __name__ == "__main__":
    main()
