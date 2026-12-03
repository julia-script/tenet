#!/usr/bin/env python3
"""Check strict Address decoding, mixed head layouts and original Vault getter observations."""
import argparse
import json
from pathlib import Path
import runpy
import sys
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

from refinement_anchors import read, replay


scalar = runpy.run_path(str(Path(__file__).with_name("check-scalar-refinement.py")))
process = runpy.run_path(str(Path(__file__).with_name("check-register-refinement.py")))["process"]
from lowering import Code, require, selector

GET = "owedTo(address)"
COMBINED = "combined(address,uint256,address)"
LIMIT = 2**160
MAX = 2**256 - 1


def independent_image():
    # Check the last address first. SHR observes high bits independently of the
    # emitter's unsigned-GT comparison to the greatest canonical address.
    body = Code()
    body.jump("bad", ("LT", "CALLDATASIZE", 4))
    for name in (COMBINED, GET):
        body.jump(name, ("EQ", selector(name), ("SHR", 224, ("CALLDATALOAD", 0))))
    body.reject()
    for name in (GET, COMBINED):
        body.label(name)
        body.jump("bad", "CALLVALUE")
        require(body, ("EQ", "CALLDATASIZE", 36 if name == GET else 100))
        for offset in ((4,) if name == GET else (68, 4)):
            body.jump("bad", ("SHR", 160, ("CALLDATALOAD", offset)))
        body.emit(("MSTORE", 41, 1))

        def load(offset):
            body.emit(("MSTORE", 9, ("CALLDATALOAD", offset)))
            return ("SLOAD", ("KECCAK", 9, 64))

        value = load(4)
        if name == COMBINED:
            body.emit(("MSTORE", 128, ("ADD", value, ("CALLDATALOAD", 36))))
            value = ("ADD", ("MLOAD", 128), load(68))
        body.emit(("MSTORE", 27, value))
        body.emit(("RETURN", 27, 32))
    runtime = body.image()
    init = Code()
    require(init, ("EQ", "CODESIZE", ("address", "end")))
    init.jump("bad", "CALLVALUE")
    init.emit(("CODECOPY", 17, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 17, len(runtime)))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("end", False)
    return init.image(), runtime


def concrete(runtime):
    state = CancunVM.get_state_class()(AtomicDB(), ExecutionContext(
        bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0), BLANK_ROOT_HASH)
    account = (0x6767).to_bytes(20, "big")
    sender = (0x358).to_bytes(20, "big")
    tx = BaseTransactionContext(0, sender)
    values = {0: 42, LIMIT-1: 96, 0x1234: 7}
    for who, amount in values.items():
        slot = int.from_bytes(keccak(who.to_bytes(32, "big") + (1).to_bytes(32, "big")), "big")
        state.set_storage(account, slot, amount)

    def invoke(name, args, expected):
        data = keccak(name.encode())[:4] + b"".join(x.to_bytes(32, "big") for x in args)
        msg = Message(200_000, account, sender, 0, data, runtime, is_static=True)
        result = state.computation_class.apply_message(state, msg, tx)
        if expected is None:
            assert result.is_error and type(result.error).__name__ == "Revert" and result.output == b""
        else:
            assert not result.is_error and result.output == expected.to_bytes(32, "big")
        assert not result.get_log_entries()

    for a in (0, LIMIT-1, 7, LIMIT, MAX):
        invoke(GET, (a,), values.get(a, 0) if a < LIMIT else None)
        for b in (a, 0x1234, LIMIT-1, LIMIT, MAX):
            wanted = (values.get(a, 0) + MAX + values.get(b, 0)) & MAX
            invoke(COMBINED, (a, MAX, b), wanted if a < LIMIT and b < LIMIT else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("tenet", "book", "legacy-book", "vault-book", "anchors"):
        ap.add_argument("--" + arg, required=True, type=Path)
    args = ap.parse_args()
    book, vault = args.book.resolve(), args.vault_book.resolve()
    tool, anchors = args.tenet.resolve(), args.anchors.resolve()
    sys.path.insert(0, str(anchors.parents[1]))

    def declaration(book, name):
        (decl,) = [d for d in book.read_text().split("\n\n") if d.startswith(name + " : ")]
        return decl

    assert declaration(book, "action.owedTo") == declaration(vault, "action.owedTo")
    assert declaration(book, "Vault.read.deposits") == declaration(vault, "Vault.read.deposits")
    cohorts = []
    for directory in (anchors, anchors / "generated"):
        f = read("vault", directory / "vault.json.gz")
        cases = [c for c in f["cases"] if c["kind"] == "call" and
                 f["blobs"][c["data"]].startswith(keccak(GET.encode())[:4].hex())]
        cohorts.append(f | {"cases": cases})
    assert [len(f["cases"]) for f in cohorts] == [35, 9]

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        target = d / "candidate.json"
        # Both exports have genuine kernel proofs, while only the strict
        # address decoder is in this refinement domain.
        process(tool, ["lower-book", args.legacy_book.resolve(), "-o", target], False, "unsupported")
        process(tool, ["lower-book", book, "-o", target], True)
        image = json.loads(target.read_bytes())
        emitted = tuple(bytes.fromhex(image[k].removeprefix("0x")) for k in ("bytecode", "deployedBytecode"))
        independent = independent_image()
        assert independent[1] != emitted[1]
        for creation, runtime in (emitted, independent):
            scalar["verify"](tool, book, d, creation, runtime, True)
            concrete(runtime)
            for f in cohorts:
                assert not replay("vault", f, creation, runtime)
        c, r = emitted
        guards = [pc for pc, op, _ in scalar["instructions"](r) if op == 0x11]
        assert len(guards) == 3 and c.endswith(r)
        for pc in guards:
            changed = r[:pc] + bytes([0x14]) + r[pc+1:]
            try:
                concrete(changed)
            except AssertionError:
                pass
            else:
                raise AssertionError("changed guard preserved every boundary observation")
            scalar["verify"](tool, book, d, c[:-len(r)] + changed, changed, False)
        # A well-typed decoder which ignores its continuation and always
        # returns None cannot be interpreted as Solidity Address decoding.
        defs = book.read_text().split("\n\n")
        (i,) = [i for i, decl in enumerate(defs) if decl.startswith("dispatch_3a_account : ")]
        header, _ = defs[i].split(" =\n", 1)
        defs[i] = header + " =\n  λ-_v0 => λ_v1 => λ_v2 => (.None,())"
        tampered = d / "altered.bendtt"
        tampered.write_text("\n\n".join(defs))
        process(tool, ["kernel", tampered], True)
        process(tool, ["lower-book", tampered, "-o", target], False, "unauthenticated")
        print("Two layouts each matched 44 original Vault getter observations and 30 Cancun inputs; three changed canonicality guards rejected.")


if __name__ == "__main__":
    main()
