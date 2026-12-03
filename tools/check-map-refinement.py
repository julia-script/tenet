#!/usr/bin/env python3
"""Compare checked logical map queries with Solidity's independently computed physical slots."""
import argparse
import json
from pathlib import Path
import runpy
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

scalar = runpy.run_path(str(Path(__file__).with_name("check-scalar-refinement.py")))
process = runpy.run_path(str(Path(__file__).with_name("check-register-refinement.py")))["process"]


def word(x):
    return x.to_bytes(32, "big")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--book", type=Path, required=True)
    parser.add_argument("--writing-book", type=Path, required=True)
    args = parser.parse_args()
    tool, book = args.tenet.resolve(), args.book.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        target = d / "image.json"
        process(tool, ["lower-book", book, "-o", target], True)
        image = json.loads(target.read_bytes())
        c, r = (bytes.fromhex(image[k].removeprefix("0x")) for k in ("bytecode", "deployedBytecode"))
        scalar["verify"](tool, book, d, c, r, True)
        assert len(image["manifest"]["assumptions"]) == 1
        assert "execution prefix" in image["manifest"]["assumptions"][0]
        writing = args.writing_book.resolve()
        process(tool, ["lower-book", writing, "-o", target], True)
        effects = json.loads(target.read_bytes())
        assert effects["manifest"]["assumptions"] == image["manifest"]["assumptions"]
        wc, wr = (bytes.fromhex(effects[k].removeprefix("0x"))
                  for k in ("bytecode", "deployedBytecode"))
        scalar["verify"](tool, writing, d, wc, wr, True)
        state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
            bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
        account = (0x7766).to_bytes(20, "big")
        users = [0x1234, 2**159 + 9, 0xff101]
        # Include a last, absent user. Seed surrounding layout and unrelated rows.
        state.set_storage(account, 0, 1000)
        for i, who in enumerate(users[:-1]):
            for slot in (1, 2):
                key = int.from_bytes(keccak(word(who) + word(slot)), "big")
                state.set_storage(account, key, 100 * slot + i)
        for i, who in enumerate(users):
            sender = who.to_bytes(20, "big")
            tx = BaseTransactionContext(0, sender)
            for slot, name in ((1, b"mine()"), (2, b"refund()")):
                payload = keccak(name)[:4]
                for static in (True, False):
                    msg = Message(500_000, account, sender, 0, payload, r, is_static=static)
                    result = state.computation_class.apply_message(state, msg, tx)
                    assert not result.is_error and result.output == word(100 * slot + i if i < 2 else 0)
                    assert not result.get_log_entries()
        # Read the old value after later stores. Check both table locations and
        # the independent fixed field. A static entry attempt must roll back.
        sender = users[0].to_bytes(20, "big")
        tx = BaseTransactionContext(0, sender)
        payload = keccak(b"bump(uint256)")[:4] + word(7)
        keys = [int.from_bytes(keccak(word(users[0]) + word(i)), "big") for i in (1, 2)]
        for static in (True, False):
            message = Message(900_000, account, sender, 0, payload, wr, is_static=static)
            result = state.computation_class.apply_message(state, message, tx)
            if static:
                assert result.is_error and type(result.error).__name__ == "WriteProtection"
                assert [state.get_storage(account, k) for k in keys] == [100, 200]
                assert state.get_storage(account, 0) == 1000
            else:
                assert not result.is_error and result.output == word(100)
                assert [state.get_storage(account, k) for k in keys] == [107, 107]
                assert state.get_storage(account, 0) == 100
                (log,) = result.get_log_entries()
                signature = int.from_bytes(keccak(b"Credited(address,uint256,uint256)"), "big")
                assert log == (account, (signature, users[0]), word(100) + word(107))
        # The modified definition still has the advertised type; its changed
        # meaning cannot be interpreted as the authentic trie update.
        decls = writing.read_text().split("\n\n")
        (i,) = [i for i, decl in enumerate(decls) if decl.startswith("map__words_3a_put : ")]
        header, _ = decls[i].split(" =\n", 1)
        decls[i] = header + " =\n  λ_v0 => λ_v1 => λ_v2 => _v0"
        changed_book = d / "changed-map.bendtt"
        changed_book.write_text("\n\n".join(decls))
        process(tool, ["kernel", changed_book], True)
        process(tool, ["lower-book", changed_book, "-o", target], False, "unauthenticated")
        assert c.endswith(r) and wc.endswith(wr)
        stores = [pc for pc, op, _ in scalar["instructions"](wr) if op == 0x55]
        assert len(stores) == 3
        for pc in stores:
            changed = wr[:pc] + bytes([0x5d]) + wr[pc + 1:]
            scalar["verify"](tool, writing, d, wc[:-len(wr)] + changed, changed, False)
        changes = {0x33: 0x34, 0x54: 0x5c}
        kept = 0
        for pc, op, _ in scalar["instructions"](r):
            if op in changes:
                changed = r[:pc] + bytes([changes[op]]) + r[pc + 1:]
                scalar["verify"](tool, book, d, c[:-len(r)] + changed, changed, False)
                kept += 1
        assert kept >= 4
        print(f"Checked address maps: 12 Cancun reads; static/ordinary update and log; "
              f"{kept} changed reads, {len(stores)} changed stores and one changed primitive refused")


if __name__ == "__main__":
    main()
