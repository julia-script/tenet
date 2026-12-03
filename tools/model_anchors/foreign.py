"""Compile the recorded external inputs into ordinary Cancun bytecode for the independent run."""

from collections import defaultdict
from eth_hash.auto import keccak


def push(value):
    width = max(1, (value.bit_length() + 7) // 8)
    return bytes([0x5F + width]) + value.to_bytes(width, "big")


class Program:
    def __init__(self):
        self.code = bytearray()
        self.labels = {}
        self.references = []
        self.data = []

    def add(self, bytecode):
        self.code.extend(bytecode)

    def label(self, name):
        self.labels[name] = len(self.code)
        self.add(b"\x5b")

    def reference(self, name):
        self.references.append((len(self.code) + 1, name))
        self.add(b"\x61\0\0")

    def memory(self, data):
        name = ("data", len(self.data))
        self.data.append((name, data))
        self.add(push(len(data)))
        self.reference(name)
        self.add(b"\x5f\x39")  # CODECOPY to offset zero

    def call(self, target, data=b"", value=0):
        self.memory(data)
        self.add(b"\x5f\x5f" + push(len(data)) + b"\x5f" + push(value) + push(target) + b"\x5a\xf1\x50")

    def finish(self):
        for name, data in self.data:
            self.labels[name] = len(self.code)
            self.add(data)
        for position, name in self.references:
            self.code[position : position + 2] = self.labels[name].to_bytes(2, "big")
        return bytes(self.code)


def quantity(raw):
    return int(raw or "0", 16)


def mock_program(groups, root, auxiliary):
    p = Program()
    # Code branches on the foreign request bytes and value, then the occurrence
    # if identical requests received distinct responses. Counters are local to
    # this foreign contract. A failed invocation naturally rolls its counter back.
    if len(groups) > 1:
        for i, (data, value) in enumerate(groups):
            p.add(
                push(value)
                + b"\x34\x14\x36\x5f\x5f\x37\x36\x5f\x20"
                + push(int.from_bytes(keccak(data), "big"))
                + b"\x14\x16"
            )
            p.reference(("group", i))
            p.add(b"\x57")
        p.add(b"\x5f\x5f\xfd")
    for i, actions in enumerate(groups.values()):
        p.label(("group", i))
        if len(actions) > 1 and (
            quantity(actions[0][0][2]) or not all(a == actions[0] for a in actions)
        ):
            for j in range(len(actions)):
                p.add(push(i) + b"\x5c" + push(j) + b"\x14")
                p.reference((i, j))
                p.add(b"\x57")
            p.add(b"\x5f\x5f\xfd")
        else:
            actions = actions[:1]
        for j, (reply, callbacks) in enumerate(actions):
            p.label((i, j))
            if j < len(actions) - 1:
                p.add(push(j + 1) + push(i) + b"\x5d")  # TSTORE
            ok, data, gift = reply
            for sender, value, readonly, payload, *_ in callbacks:
                # Use an actual nested CALL via the recorded caller's proxy.
                # STATICCALL on the parent propagates automatically to descendants.
                proxy = Program()
                proxy.call(root, bytes.fromhex(payload), quantity(value))
                proxy.add(b"\x00")
                auxiliary(quantity(sender), proxy.finish(), quantity(value))
                p.call(quantity(sender))
            if quantity(gift):
                # SELFDESTRUCT transfers the pre-funded helper balance, even
                # under EIP-6780. Include the prestate and code in the corpus.
                helper = auxiliary(None, push(root) + b"\xff", quantity(gift))
                p.call(helper)
            result = bytes.fromhex(data)
            p.memory(result)
            p.add(push(len(result)) + b"\x5f" + (b"\xf3" if ok else b"\xfd"))
    return p.finish()


def foreign(calls, replies, schedule, root, sender):
    mock = defaultdict(lambda: defaultdict(list))
    accounts = {}
    reserved = {root, sender} | {quantity(call[0]) for call in calls}
    fresh = 0x10000

    def auxiliary(address, program, funds):
        nonlocal fresh
        if address is None:
            while fresh in reserved or fresh in accounts:
                fresh += 1
            address = fresh
            fresh += 1
        if address in reserved:
            raise ValueError("callback proxy conflicts with a participant")
        if address in accounts and accounts[address] != (program, funds):
            raise ValueError("incompatible proxy programs at one address")
        accounts[address] = (program, funds)
        return address

    n = 0
    child = 0
    for call in calls:
        address = quantity(call[0])
        if 1 <= address <= 10:  # The protocol supplies the implementation.
            continue
        if call[-1]:
            raise ValueError("nested foreign requests need their own local schedule")
        if n >= len(replies):
            # A true self-call uses the deployed subject's actual code. The
            # canonical corpus preserves any discrepancy with an abstract reply.
            if address == root:
                continue
            raise ValueError("foreign call has no original external input")
        take = schedule[1][n] if schedule and n < len(schedule[1]) else 0
        descendants = schedule[2][child : child + take] if take else []
        child += take
        if address != root:
            key = (bytes.fromhex(call[2]), quantity(call[1]))
            mock[address][key].append((replies[n], descendants))
        n += 1
    for address, groups in mock.items():
        accounts[address] = (mock_program(groups, root, auxiliary), 0)
    return accounts
