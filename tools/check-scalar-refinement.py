#!/usr/bin/env python3
"""Check raw scalar images against a genuine Math book and an independent Cancun execution."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "spike/certificate"))
from lowering import Code, require  # independent hand assembler from S1

SENDER = (0x1234).to_bytes(20, "big")
ACCOUNT = (0x5678).to_bytes(20, "big")
NAMES = ("difference(uint256,uint256)", "double(uint256)")
SELECTORS = tuple(int.from_bytes(keccak(name.encode())[:4], "big") for name in NAMES)
MAX = 2**256 - 1
RARE = 2**248 + 19


def independent_image(reject_one_word=False):
    # One reject block, two dispatch arms in the opposite order to the source,
    # unaligned return memory and a different constructor copy destination.
    body = Code()
    body.jump("bad", ("LT", "CALLDATASIZE", 4))
    for i in (1, 0):
        body.jump(str(i), ("EQ", ("SHR", 224, ("CALLDATALOAD", 0)), SELECTORS[i]))
    body.reject()
    for i in (0, 1):
        body.label(str(i))
        require(body, ("EQ", "CALLDATASIZE", 36 if i else 68))
        body.jump("bad", "CALLVALUE")
        x = ("CALLDATALOAD", 4)
        if i and reject_one_word:
            body.jump("bad", ("EQ", x, RARE))
        result = ("ADD", x, x) if i else ("SUB", x, ("CALLDATALOAD", 36))
        body.emit(("MSTORE", 13, result))
        body.emit(("RETURN", 13, 32))
    runtime = body.image()
    init = Code()
    require(init, ("EQ", "CODESIZE", ("address", "end")))
    init.jump("bad", "CALLVALUE")
    init.emit(("CODECOPY", 23, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 23, len(runtime)))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("end", False)
    return init.image(), runtime


def executions(creation, runtime, rare=False):
    state = CancunVM.get_state_class()(
        AtomicDB(),
        ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0),
        BLANK_ROOT_HASH,
    )
    state.set_balance(SENDER, 100)
    tx = BaseTransactionContext(0, SENDER)
    outcomes = []

    def run(create, payload, value, expect):
        snap = state.snapshot()
        code = creation + payload if create else runtime
        msg = Message(
            1_000_000,
            b"" if create else ACCOUNT,
            SENDER,
            value,
            b"" if create else payload,
            code,
            create_address=ACCOUNT if create else None,
        )
        invoke = (
            state.computation_class.apply_create_message
            if create
            else state.computation_class.apply_message
        )
        result = invoke(state, msg, tx)
        actual = (
            type(result.error).__name__ if result.is_error else "success",
            bytes(result.output),
            tuple(result.get_log_entries()),
            state.get_balance(ACCOUNT),
            state.get_storage(ACCOUNT, 0),
        )
        outcomes.append((actual, expect))
        state.revert(snap)

    for extra, value in ((b"", 0), (b"", 1), (b"\0", 0)):
        run(True, extra, value, runtime if not value and not extra else None)
    for selector, args in ((0, (2, 9)), (0, (MAX, 7)), (1, (8,)), (1, (2**255,))):
        body = SELECTORS[selector].to_bytes(4, "big") + b"".join(n.to_bytes(32, "big") for n in args)
        expect = (args[0] - args[1] if selector == 0 else 2 * args[0]) & MAX
        run(False, body, 0, expect.to_bytes(32, "big"))
        run(False, body, 1, None)
        run(False, body[:-1], 0, None)
        run(False, body + b"\0", 0, None)
    if rare:
        run(
            False,
            SELECTORS[1].to_bytes(4, "big") + RARE.to_bytes(32, "big"),
            0,
            (2 * RARE).to_bytes(32, "big"),
        )
    for bad in (b"", b"\x12", b"\xff" * 36, b"\xef" * 68):
        run(False, bad, 0, None)
    return outcomes


def instructions(code):
    pc = 0
    while pc < len(code):
        op = code[pc]
        length = op - 0x5F if 0x60 <= op <= 0x7F else 0
        yield pc, op, code[pc + 1 : pc + 1 + length]
        pc += 1 + length


def mutations(creation, runtime):
    # Only classify a mutation as kept if actual Cancun execution changes.
    # Update the runtime embedded in initcode as well, so the verifier cannot
    # reject an altered method merely by noticing an image/blob disagreement.
    if not creation.endswith(runtime):
        raise ValueError("these scalar emitter fixtures must embed their supplied runtime")
    prefix = creation[: -len(runtime)]
    for create, code in ((True, prefix), (False, runtime)):
        for pc, op, data in instructions(code):
            candidate = None
            if create and op in (0x34, 0x38, 0x39):
                family = {0x34: "init-value", 0x38: "init-args", 0x39: "install"}[op]
                candidate = bytes([0x37 if op == 0x39 else 0x5F])
            if not create:
                immediate = int.from_bytes(data, "big")
                if data and immediate in SELECTORS:
                    family = "selector"
                    candidate = bytes([op]) + SELECTORS[1 - SELECTORS.index(immediate)].to_bytes(
                        len(data), "big"
                    )
                elif op in (1, 3):
                    family = "arithmetic"
                    candidate = bytes([4 - op])
                elif op == 0x34:
                    family = "entry-value"
                    candidate = b"\x5f"
                elif data and immediate in (36, 68):
                    family = "word-or-size"
                    candidate = bytes([op]) + (immediate - 1).to_bytes(len(data), "big")
            if candidate:
                altered = code[:pc] + candidate + code[pc + len(candidate) :]
                yield family, pc, (altered + runtime, runtime) if create else (prefix + altered, altered)


def command(args):
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    return proc.returncode, proc.stdout.decode(errors="replace")


def verify(tool, book, directory, creation, runtime, accept):
    init_file, runtime_file = directory / "creation.bin", directory / "runtime.bin"
    init_file.write_bytes(creation)
    runtime_file.write_bytes(runtime)
    code, message = command([tool, "validate-image", "--book", book, init_file, runtime_file])
    if (code == 0) != accept or (
        "bytecode refinement checked" if accept else "bytecode refinement rejected"
    ) not in message:
        raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument(
        "--book", type=Path, required=True, help="checked uniform examples/word-views Math book"
    )
    args = parser.parse_args()
    tool = args.tenet.resolve()
    book = args.book.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        path = directory / "math.json"
        code, message = command([tool, "lower-book", book, "-o", path])
        if code:
            raise AssertionError(message)
        artifact = json.loads(path.read_bytes())
        emitted = tuple(
            bytes.fromhex(artifact[k].removeprefix("0x")) for k in ("bytecode", "deployedBytecode")
        )
        # A single additional restriction changes none of the ordinary Math probes.
        # The all-input symbolic checker must nevertheless refuse it.
        rare_image = independent_image(reject_one_word=True)
        ordinary_observations = executions(*rare_image)
        assert all(
            actual == ("Revert" if expected is None else "success", expected or b"", (), 0, 0)
            for actual, expected in ordinary_observations
        )
        rare_observations = executions(*rare_image, rare=True)
        assert any(
            actual[0] == "Revert" and expected == (2 * RARE).to_bytes(32, "big")
            for actual, expected in rare_observations
        )
        verify(tool, book, directory, *rare_image, False)
        for label, images in (("emitted", emitted), ("independently assembled", independent_image())):
            creation, runtime = images
            baseline = executions(*images)
            for got, expected in baseline:
                if got != ("Revert" if expected is None else "success", expected or b"", (), 0, 0):
                    raise AssertionError(f"{label}: unexpected Cancun result {got}")
            verify(tool, book, directory, *images, True)
            changed, equivalent = Counter(), Counter()
            for family, pc, altered in mutations(*images):
                observed = executions(*altered)
                # The successful CREATE output contains the mutated runtime.
                # Only compare it against that runtime for runtime mutations.
                before = [x[0] for x in baseline]
                after = [x[0] for x in observed]
                if runtime != altered[1] and after[0][1] == altered[1]:
                    after[0] = (after[0][0], runtime, *after[0][2:])
                if before == after:
                    equivalent[family] += 1
                    continue
                verify(tool, book, directory, *altered, False)
                changed[family] += 1
            required = {
                "init-value",
                "init-args",
                "install",
                "selector",
                "arithmetic",
                "entry-value",
                "word-or-size",
            }
            if set(changed) != required:
                raise AssertionError(f"{label} missing observable mutations {required - set(changed)}")
            print(label, "rejected", dict(changed), "indistinguishable", dict(equivalent), flush=True)


if __name__ == "__main__":
    main()
