#!/usr/bin/env python3
"""Replay both pinned Register cohorts using images produced from the checked uniform book."""

import argparse
import copy
import gzip
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext


def independent_image():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spike/certificate"))
    from lowering import Code, require, selector

    body = Code()
    methods = ("last()", "credit()", "current()", "advance(uint256)")
    body.jump("bad", ("LT", "CALLDATASIZE", 4))
    for name in methods:
        body.jump(name, ("EQ", selector(name), ("SHR", 224, ("CALLDATALOAD", 0))))
    body.reject()
    for name in reversed(methods):
        body.label(name)
        require(body, ("EQ", "CALLDATASIZE", 36 if name == "advance(uint256)" else 4))
        if name != "credit()":
            body.jump("bad", "CALLVALUE")
        if name == "advance(uint256)":
            body.emit(("SLOAD", 0))
            body.raw.append(0x80)  # Keep the pre-write value on the EVM stack.
            body.emit(("CALLDATALOAD", 4))
            body.emit("ADD")
            body.emit(("SSTORE", 0))
            body.emit(("SSTORE", 1))
            body.emit("STOP")
        elif name == "credit()":
            body.emit(("SSTORE", 0, ("ADD", "CALLVALUE", ("SLOAD", 0))))
            body.emit("STOP")
        else:
            body.emit(("MSTORE", 17, ("SLOAD", int(name == "last()"))))
            body.emit(("RETURN", 17, 32))
    runtime = body.image()
    init = Code()
    init.jump("bad", "CALLVALUE")
    require(init, ("EQ", "CODESIZE", ("address", "end")))
    init.emit(("CODECOPY", 23, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 23, len(runtime)))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("end", False)
    return init.image(), runtime


def process(tool, arguments, success, diagnostic=None):
    command = subprocess.run([tool, *arguments], capture_output=True, text=True, timeout=90)
    if (command.returncode == 0) != success or (
        diagnostic and diagnostic not in command.stderr + command.stdout
    ):
        raise AssertionError((arguments, command.returncode, command.stderr, command.stdout))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--book", type=Path, required=True)
    parser.add_argument(
        "--anchors", type=Path, required=True, help="M2 tools/fixtures/anchors directory"
    )
    args = parser.parse_args()
    suite = args.anchors.resolve()
    sys.path.insert(0, str(suite.parents[1]))
    from anchor_observations import Corpus, digest, restore

    def replay(frozen, creation, runtime):
        oracle = Corpus(
            "register", {"bytecode": "0x" + creation.hex(), "deployedBytecode": "0x" + runtime.hex()}
        )
        vm = oracle.vm()
        blobs = frozen["blobs"] | oracle.data["blobs"]
        old_init = bytes.fromhex(blobs[frozen["creation"]])

        def adjusted(state_id):
            allocation = copy.deepcopy(frozen["states"][state_id])
            for account in allocation.values():
                if account.get("code") == frozen["runtime"]:
                    account["code"] = oracle.data["runtime"]
            return allocation

        different = []
        for i, expected in enumerate(frozen["cases"]):
            create = expected["kind"] == "create"
            account = bytes.fromhex(expected["address"])
            env = expected["environment"]
            before = adjusted(expected["before"])
            state = restore(vm, {"blobs": blobs, "states": {"input": before}}, "input", env)
            code = bytes.fromhex(blobs[expected["code"]])
            if create:
                if not code.startswith(old_init):
                    raise ValueError("unknown constructor mutation in the anchor corpus")
                code = creation + code[len(old_init) :]
            elif expected["code"] == frozen["runtime"]:
                code = runtime
            else:
                raise ValueError("unexpected foreign input for Register")
            msg = Message(
                expected["gas"],
                b"" if create else account,
                bytes.fromhex(expected["sender"]),
                int(expected["value"], 16),
                bytes.fromhex(blobs[expected["data"]]),
                code,
                code_address=bytes.fromhex(expected["code_address"]) or None,
                create_address=account if create else None,
                is_static=expected["static"],
                should_transfer_value=expected["transfer_value"],
            )
            tx = BaseTransactionContext(env["gas_price"], bytes.fromhex(env["origin"]))
            cls = state.computation_class
            run = cls.apply_create_message if create else cls.apply_message
            run(state, msg, tx)
            actual = oracle.data["cases"].pop()
            wanted_output = expected["output"]
            if create and expected["status"] == "success":
                assert wanted_output == frozen["runtime"]
                wanted_output = oracle.data["runtime"]
            if expected["children"]:
                raise ValueError("Register unexpectedly has a recorded outbound call")
            if (
                actual["status"] != expected["status"]
                or actual["output"] != wanted_output
                or actual["logs"] != expected["logs"]
                or actual["children"]
                or oracle.data["states"][actual["at_entry"]] != adjusted(expected["at_entry"])
                or oracle.data["states"][actual["after"]] != adjusted(expected["after"])
            ):
                different.append(i)
        return different

    def read(path):
        payload = gzip.decompress(path.read_bytes())
        index = json.loads((path.parent / "index.json").read_text())["register"]
        assert digest(payload) == index["sha256"]
        data = json.loads(payload)
        assert len(data["cases"]) == index["root_cases"]
        return data

    inputs = [read(d / "register.json.gz") for d in (suite, suite / "generated")]
    tool, book = args.tenet.resolve(), args.book.resolve()
    with tempfile.TemporaryDirectory() as scratch:
        directory = Path(scratch)
        path = directory / "candidate.json"
        process(tool, ["lower-book", book, "-o", path], True)
        candidate = json.loads(path.read_bytes())
        creation = bytes.fromhex(candidate["bytecode"].removeprefix("0x"))
        runtime = bytes.fromhex(candidate["deployedBytecode"].removeprefix("0x"))
        if not creation.endswith(runtime):
            raise ValueError("Register mutation fixture expects the embedded runtime at end of initcode")
        init_file, run_file = directory / "init.bin", directory / "runtime.bin"

        def check(c, r, accept):
            init_file.write_bytes(c)
            run_file.write_bytes(r)
            process(
                tool,
                ["validate-image", "--book", book, init_file, run_file],
                accept,
                "bytecode refinement checked" if accept else "bytecode refinement rejected",
            )

        check(creation, runtime, True)
        original_book = book.read_text()

        def edit(name, adapt):
            declarations = original_book.split("\n\n")
            (i,) = [
                j for j, declaration in enumerate(declarations) if declaration.startswith(name + " : ")
            ]
            ty, body = declarations[i].split(" =\n", 1)
            changed = adapt(body)
            if changed == body:
                raise ValueError(f"missing control in {name}")
            declarations[i] = ty + " =\n" + changed
            changed_book = directory / "changed.bendtt"
            changed_book.write_text("\n\n".join(declarations))
            return changed_book

        def nonzero_first_field(body):
            start = body.index("(Word.zero ")
            depth = 0
            for end in range(start, len(body)):
                depth += (body[end] == "(") - (body[end] == ")")
                if depth == 0:
                    word = runpy.run_path(str(Path(__file__).with_name("check-uniform-anchors.py")))[
                        "word"
                    ]
                    return body[:start] + word(1, 256) + body[end + 1 :]
            raise ValueError("unbalanced initial Word")

        # These modified books still pass both kernels before projection.
        for name, adapt, diagnostic in (
            (
                "uniform_3a_static",
                lambda body: body.replace("():_v6", "(): (.False,())"),
                "unauthenticated",
            ),
            ("action.init", lambda _: "  action.current", "unsupported"),
            ("empty__state", nonzero_first_field, "unsupported"),
        ):
            changed_book = edit(name, adapt)
            process(tool, ["kernel", changed_book], True)
            process(tool, ["lower-book", changed_book, "-o", path], False, diagnostic)
            process(
                tool, ["validate-image", "--book", changed_book, init_file, run_file], False, diagnostic
            )
        # A different getter still projects, and the original runtime must no
        # longer validate. Its bytecode is determined by the actual getter body.
        changed_book = edit(
            "action.last", lambda body: body.replace("Register.read.previous", "Register.read.value")
        )
        process(tool, ["kernel", changed_book], True)
        process(tool, ["lower-book", changed_book, "-o", path], True)
        process(
            tool,
            ["validate-image", "--book", changed_book, init_file, run_file],
            False,
            "bytecode refinement rejected",
        )

        second = independent_image()
        if runtime == second[1]:
            raise AssertionError("independent Register layout matches emitter")
        for label, (creation, runtime) in (("emitted", (creation, runtime)), ("hand-assembled", second)):
            prefix = creation[: -len(runtime)]
            check(creation, runtime, True)
            for f in inputs:
                changes = replay(f, creation, runtime)
                if changes:
                    raise AssertionError(f"candidate disagrees with frozen Register frames {changes}")
            kept = {0x54: 0, 0x55: 0}
            equivalent = 0
            pc = 0
            while pc < len(runtime):
                op = runtime[pc]
                if op in kept:
                    # Replace one persistent access by its transient counterpart.
                    changed = runtime[:pc] + bytes([0x5C if op == 0x54 else 0x5D]) + runtime[pc + 1 :]
                    mutant = prefix + changed
                    if any(replay(f, mutant, changed) for f in inputs):
                        check(mutant, changed, False)
                        kept[op] += 1
                    else:
                        equivalent += 1
                pc += 1 + (op - 0x5F if 0x60 <= op <= 0x7F else 0)
            if not all(kept.values()):
                raise AssertionError("missing independently observable read or write mutation")
            print(
                f"{label} Register: {sum(len(f['cases']) for f in inputs)} frozen Cancun frames replayed; "
                f"{kept[0x54]} changed loads and {kept[0x55]} changed stores rejected, "
                f"{equivalent} indistinguishable"
            )



if __name__ == "__main__":
    main()
