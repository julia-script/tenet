"""Substitute candidate code in frozen local-frame Cancun observations and compare all effects."""
import copy
import gzip
import json

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext


def replay(project, frozen, creation, runtime, references=(), nested=False, fixed_gas=False, storage_projection=None, distinguish_staticcall=False):
    from anchor_observations import Corpus, restore

    class CallCorpus(Corpus):
        def wrap(self, kind, invoke, state, msg, tx, parent):
            if distinguish_staticcall and kind == "call" and parent is not None:
                opcode = parent.msg.code[parent.code.program_counter-1]
                if opcode == 0xfa:
                    kind = "staticcall"
                elif opcode != 0xf1:
                    raise ValueError(f"unexpected child instruction 0x{opcode:02x}")
            return super().wrap(kind, invoke, state, msg, tx, parent)

    oracle = CallCorpus(
        project, {"bytecode": "0x" + creation.hex(), "deployedBytecode": "0x" + runtime.hex()}
    )
    vm = oracle.vm()
    blobs = frozen["blobs"] | oracle.data["blobs"]
    images = [(frozen["creation"], frozen["runtime"]), *references]
    prefixes = [bytes.fromhex(blobs[original]) for original, _ in images]
    runtimes = {original for _, original in images}

    def adjusted(state_id):
        allocation = copy.deepcopy(frozen["states"][state_id])
        for account in allocation.values():
            if account.get("code") in runtimes:
                account["code"] = oracle.data["runtime"]
        if storage_projection is not None:
            storage_projection(allocation)
        return allocation

    def children_match(wanted, actual):
        if len(wanted) != len(actual):
            return False
        for old, new in zip(wanted, actual):
            # Forwarded gas under Available depends on the caller's own code
            # cost. The symbolic CALL check separately verifies the GAS policy.
            if fixed_gas and new["gas"] != old["gas"]:
                return False
            for key in ("kind", "address", "code_address", "sender", "value", "static",
                        "transfer_value", "data", "status", "output", "logs"):
                if old[key] != new[key]:
                    return False
            code_id = oracle.data["runtime"] if old["code"] in runtimes else old["code"]
            if new["code"] != code_id:
                return False
            for key in ("before", "at_entry", "after"):
                if adjusted(old[key]) != oracle.data["states"][new[key]]:
                    return False
            if not children_match(old["children"], new["children"]):
                return False
        return True

    different = []
    for i, expected in enumerate(frozen["cases"]):
        create = expected["kind"] == "create"
        account = bytes.fromhex(expected["address"])
        env = expected["environment"]
        before = adjusted(expected["before"])
        state = restore(vm, {"blobs": blobs, "states": {"input": before}}, "input", env)
        code = bytes.fromhex(blobs[expected["code"]])
        if create:
            old_init = next((p for p in prefixes if code.startswith(p)), None)
            if old_init is None:
                raise ValueError("unknown constructor mutation in the anchor corpus")
            code = creation + code[len(old_init) :]
        elif expected["code"] in runtimes:
            code = runtime
        else:
            raise ValueError("unexpected foreign input in local contract cohort")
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
            assert wanted_output in runtimes
            wanted_output = oracle.data["runtime"]
        if expected["children"] and not nested:
            raise ValueError("unexpected outbound call in local contract cohort")
        if (
            actual["status"] != expected["status"]
            or actual["output"] != wanted_output
            or actual["logs"] != expected["logs"]
            or not children_match(expected["children"], actual["children"])
            or oracle.data["states"][actual["at_entry"]] != adjusted(expected["at_entry"])
            or oracle.data["states"][actual["after"]] != adjusted(expected["after"])
        ):
            different.append(i)
    return different

def read(project, path):
    from anchor_observations import digest

    payload = gzip.decompress(path.read_bytes())
    index = json.loads((path.parent / "index.json").read_text())[project]
    assert digest(payload) == index["sha256"]
    data = json.loads(payload)
    assert len(data["cases"]) == index["root_cases"]
    return data
