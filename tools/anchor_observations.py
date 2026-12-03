"""Observe the existing py-evm fixtures without changing opcode or transaction semantics."""
from collections import defaultdict
from hashlib import sha256
import json

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext

from eth.vm.forks.cancun import CancunVM


def digest(data):
    return sha256(data).hexdigest()


def canonical(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


def restore(vm, data, state_id, env):
    context = ExecutionContext(bytes.fromhex(env["coinbase"]), env["timestamp"], env["block"],
                               env["difficulty"], bytes.fromhex(env["random"]), env["gas_limit"],
                               [], env["chain"], env["base_fee"], 0)
    state = vm.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    for raw_address, fields in data["states"][state_id].items():
        address = bytes.fromhex(raw_address)
        state.touch_account(address)
        state.observed[address]
        for name, setter in (("nonce", state.set_nonce), ("balance", state.set_balance)):
            if name in fields:
                setter(address, int(fields[name], 16))
        if "code" in fields:
            state.set_code(address, bytes.fromhex(data["blobs"][fields["code"]]))
        for slot, value in fields.get("storage", {}).items():
            state.set_storage(address, int(slot, 16), int(value, 16))
        for slot, value in fields.get("transient", {}).items():
            state.set_transient_storage(address, int(slot, 16), int(value, 16).to_bytes(32, "big"))
    return state


class Corpus:
    def __init__(self, name, artifact):
        self.creation = bytes.fromhex(artifact["bytecode"][2:])
        self.runtime = bytes.fromhex(artifact["deployedBytecode"][2:])
        self.data = {"format": 1, "project": name, "creation": digest(self.creation),
                     "runtime": digest(self.runtime), "blobs": {}, "states": {}, "cases": []}
        self.blob(self.creation)
        self.blob(self.runtime)
        self.frames = []
        self.active = []

    def blob(self, value):
        key = digest(value)
        self.data["blobs"].setdefault(key, value.hex())
        return key

    def snapshot(self, state):
        accounts = {}
        for addr in sorted(state.observed):
            account = {}
            for name, value in (("balance", state.get_balance(addr)), ("nonce", state.get_nonce(addr))):
                if value:
                    account[name] = hex(value)
            code = state.get_code(addr)
            if code:
                account["code"] = self.blob(code)
            for name, getter in (("storage", state.get_storage), ("transient", state.get_transient_storage)):
                slots = {}
                for slot in sorted(state.observed[addr]):
                    value = getter(addr, slot)
                    if isinstance(value, bytes):
                        value = int.from_bytes(value, "big")
                    if value:
                        slots[hex(slot)] = hex(value)
                if slots:
                    account[name] = slots
            if account or state.account_exists(addr):
                accounts[addr.hex()] = account
        key = digest(canonical(accounts))
        self.data["states"].setdefault(key, accounts)
        return key

    def wrap(self, kind, invoke, state, msg, tx, parent):
        # py-evm internally uses apply_message to execute the same CREATE.
        if self.active and self.active[-1] is msg:
            return invoke(state, msg, tx, parent)
        for addr in (msg.storage_address, msg.code_address, msg.sender, tx.origin):
            if addr:
                state.observed[addr]
        frame = {"kind": kind, "sender": msg.sender.hex(), "address": msg.storage_address.hex(),
                 "code_address": msg.code_address.hex(), "value": hex(msg.value), "static": msg.is_static,
                 "transfer_value": msg.should_transfer_value, "gas": msg.gas, "data": self.blob(msg.data_as_bytes),
                 "code": self.blob(msg.code), "before": self.snapshot(state), "children": []}
        if kind == "create" and msg.code.startswith(self.creation):
            frame["constructor_args"] = self.blob(msg.code[len(self.creation):])
        if self.frames:
            self.frames[-1]["children"].append(frame)
        else:
            ctx = state.execution_context
            frame["environment"] = {"timestamp": ctx.timestamp, "block": ctx.block_number,
                                    "chain": ctx.chain_id, "coinbase": ctx.coinbase.hex(),
                                    "gas_price": tx.gas_price, "origin": tx.origin.hex(),
                                    "gas_limit": ctx.gas_limit, "base_fee": ctx.base_fee_per_gas,
                                    "difficulty": ctx.difficulty, "random": ctx.mix_hash.hex()}
            self.data["cases"].append(frame)
        self.frames.append(frame)
        self.active.append(msg)
        try:
            result = invoke(state, msg, tx, parent)
            frame["status"] = type(result.error).__name__ if result.is_error else "success"
            frame["output"] = self.blob(result.output)
            frame["logs"] = [[a.hex(), [hex(t) for t in topics], self.blob(data)]
                             for a, topics, data in result.get_log_entries()]
            frame["after"] = self.snapshot(state)
            return result
        finally:
            self.frames.pop()
            self.active.pop()

    def vm(self):
        corpus = self
        base = CancunVM.get_state_class()

        class Computation(base.computation_class):
            @classmethod
            def apply_message(cls, state, message, transaction_context, parent_computation=None):
                return corpus.wrap("call", super().apply_message, state, message, transaction_context, parent_computation)

            @classmethod
            def apply_create_message(cls, state, message, transaction_context, parent_computation=None):
                return corpus.wrap("create", super().apply_create_message, state, message, transaction_context, parent_computation)

            @classmethod
            def apply_computation(cls, state, message, transaction_context, parent_computation=None):
                # Here the child has already received value. This is the account
                # a foreign callee actually sees at the call boundary.
                corpus.frames[-1]["at_entry"] = corpus.snapshot(state)
                return super().apply_computation(state, message, transaction_context, parent_computation)

        class TrackingState(base):
            computation_class = Computation

            def __init__(self, *args, **kwargs):
                self.observed = defaultdict(set)
                super().__init__(*args, **kwargs)

            def set_storage(self, address, slot, value):
                self.observed[address].add(slot)
                return super().set_storage(address, slot, value)

            def set_transient_storage(self, address, slot, value):
                self.observed[address].add(slot)
                return super().set_transient_storage(address, slot, value)

            def set_balance(self, address, balance):
                self.observed[address]
                return super().set_balance(address, balance)

            def set_code(self, address, code):
                self.observed[address]
                return super().set_code(address, code)

            def set_nonce(self, address, nonce):
                self.observed[address]
                return super().set_nonce(address, nonce)

        return CancunVM.configure(_state_class=TrackingState)
