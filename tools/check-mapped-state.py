#!/usr/bin/env python3
"""Exercise lexical map values, aliasing updates, nested hashes, and rollback on Cancun."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parent
ABI = runpy.run_path(str(TOOLS / "check-solidity-calldata.py"))
SOLIDITY = """
pragma solidity 0.8.30;
contract Ledger {
    mapping(address => uint256) private balances;
    mapping(address => mapping(address => uint256)) private allowances;
    function balanceOf(address who) external view returns (uint256) {return balances[who];}
    function allowance(address src, address spender) external view returns (uint256) {return allowances[src][spender];}
    function adjust(address src, address dst, uint256 n) external {
        unchecked {
            uint256 prior = balances[src];
            balances[src] = prior - n;
            balances[dst] = balances[dst] + n;
            allowances[src][dst] = prior;
            allowances[dst][src] = allowances[dst][src] + n;
        }
    }
}
"""


def word(n):
    return n.to_bytes(32, "big")


def slot(key, base):
    return int.from_bytes(keccak(word(key) + word(base)), "big")


def observe(code):
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    account, sender = bytes.fromhex("39" * 20), (7).to_bytes(20, "big")
    keys = (0, 7, 19)
    slots = [slot(k, 0) for k in keys] + [slot(k, slot(j, 1)) for j in keys for k in keys]
    for i, address in enumerate(slots):
        state.set_storage(account, address, i * i + 27)
    tx = BaseTransactionContext(0, sender)
    receipts = []
    def call(signature, args, static):
        data = keccak(signature.encode())[:4] + b"".join(map(word, args))
        msg = Message(500_000, account, sender, 0, data, code, is_static=static)
        result = state.computation_class.apply_message(state, msg, tx)
        receipts.append((type(result.error).__name__ if result.is_error else "success", result.output,
                         result.get_log_entries(), tuple(state.get_storage(account, k) for k in slots)))
    for src in keys:
        for dst in keys:
            call("adjust(address,address,uint256)", (src, dst, 2**256 - 1), True)
            call("adjust(address,address,uint256)", (src, dst, 11), False)
            call("balanceOf(address)", (src,), True)
            call("allowance(address,address)", (src, dst), True)
            call("allowance(address,address)", (dst, src), True)
    return receipts


def check_sparse_reads(tool, folder, env):
    fields = ", ".join(f"who{i}: Address" for i in range(31))
    wide = f"""import Base

contract Wide:
  state:
    book: Map<Address, Map<Address,U256>>
  view peek({fields}) -> U256: self.book[who1][who0]
"""
    callback = """import Base

event Seen{value: U256}

contract Saved:
  state:
    book: Map<Address, Map<Address,U256>>
  entry check(+who: Address, +other: Address, value: U256):
    do Tx<Saved,Unit>:
      prior: U256 <- self.book[who][other]
      self.book[who][other] := value
      Tx.send(who, U256.zero())
      Tx.emit(Seen{prior})
"""
    for name, source in (("wide", wide), ("saved", callback),
                         ("resumed", callback.replace("Seen{prior}", "Seen{self.book[who][other]}"))):
        path = folder / f"{name}.tenet"
        path.write_text(source)
        book, image = path.with_suffix(".bendtt"), path.with_suffix(".json")
        subprocess.run([tool, "prove", "--verdict", path, "-o", book], env=env, check=True)
        lowered = subprocess.run([tool, "lower-book", book, "-o", image], env=env, capture_output=True)
        if name == "resumed":
            assert lowered.returncode and b"unsupported entry or initializer" in lowered.stderr, lowered.stderr
            continue
        lowered.check_returncode()
        if name == "saved":
            obj = json.loads(image.read_bytes())
            candidate = [bytes.fromhex(obj[key][2:]) for key in ("bytecode", "deployedBytecode")]
            ABI["VERIFY"](tool, book, folder, *candidate, True)
            # The two address arguments share a type. Swapping them still typechecks.
            old = "((map__words_3a_get ((map__words_3a_get__row _v0) _v1)) _v2)"
            new = "((map__words_3a_get ((map__words_3a_get__row _v0) _v2)) _v1)"
            original = book.read_text()
            assert original.count(old) == 1
            book.write_text(original.replace(old, new))
            rejected = subprocess.run([tool, "lower-book", book, "-o", image], env=env, capture_output=True)
            assert rejected.returncode and b"unauthenticated library semantics" in rejected.stderr, rejected.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--solc", required=True, type=Path)
    args = parser.parse_args()
    tool = args.tenet.resolve()
    reference, layout = ABI["compile_reference"](args.solc.resolve(), "Ledger", SOLIDITY)
    expected = observe(reference)
    assert sum(x[0] == "WriteProtection" for x in expected) == 9
    with tempfile.TemporaryDirectory() as workspace:
        folder = Path(workspace)
        src = folder / "app.tenet"
        shutil.copy(TOOLS / "fixtures/checked-map-alias.tenet", src)
        (folder / "LAWS.tenet").write_text("import Base\nimport Tenet.Uniform as U\nimport ./app.tenet as V\n")
        (folder / "PROOF.tenet").write_text("import Base\nimport ./LAWS.tenet as L\n")
        verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
        env = {"PATH": "/nonexistent", "HOME": workspace, "TENET_BENDTT": verifier}
        subprocess.run([tool, "build", "--release", "-o", "artifact.json"], cwd=folder, env=env, check=True)
        artifact = json.loads((folder / "artifact.json").read_bytes())
        assert artifact["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        assert artifact["storageLayout"]["types"] == layout["types"]
        assert artifact["storageLayout"]["storage"] == [{k: item[k] for k in ("label", "slot", "offset", "type")}
                                                        for item in layout["storage"]]
        runtime = bytes.fromhex(artifact["deployedBytecode"][2:])
        assert observe(runtime) == expected
        book = folder / "checked.bendtt"
        subprocess.run([tool, "prove", "--verdict", src, "-o", book], env=env, check=True)
        check_sparse_reads(tool, folder, env)
        # A type-correct source substitution swaps the two address keys of one write.
        src.write_text(src.read_text().replace("self.allowances[src][dst] := prior",
                                               "self.allowances[dst][src] := prior"))
        wrong = folder / "changed.bendtt"
        subprocess.run([tool, "prove", "--verdict", src, "-o", wrong], env=env, check=True)
        image = folder / "changed.json"
        subprocess.run([tool, "lower-book", wrong, "-o", image], env=env, check=True)
        changed = json.loads(image.read_bytes())
        c, r = [bytes.fromhex(changed[key][2:]) for key in ("bytecode", "deployedBytecode")]
        assert expected != observe(r)
        ABI["VERIFY"](tool, book, folder, c, r, False)
    print(f"Matched solc layout and {len(expected)} Cancun receipts including aliased keys, historical reads and rollback.")


if __name__ == "__main__":
    main()
