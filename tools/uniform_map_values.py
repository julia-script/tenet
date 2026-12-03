"""Build canonical typed tries directly from saved Solidity storage slots."""
from collections import defaultdict
import re

from uniform_banked_layout import Layout

SCALARS = {
    "U256": ("uint256", None, 256),
    "Bool": ("bool", "Bool", 8),
    "Address": ("address", "trace_3a_Address", 160),
    "I256": ("int256", "signed_3a_I256", 256),
    "Bytes32": ("bytes32", "bytes32_3a_Bytes32", 256),
}



class Record:
    def __init__(self, schema, descriptor):
        self.name = descriptor["label"].removeprefix("struct ").rsplit(".", 1)[-1]
        if not re.fullmatch(r"[A-Za-z_]\w*", self.name):
            raise ValueError("invalid Solidity record type")
        self.layout = Layout({"types": schema["types"], "storage": descriptor["members"]}, [])
        self.masks = {slot: mask for (_, slot), mask in self.layout.used.items()}
        size = int(descriptor["numberOfBytes"])
        if not self.masks or size <= 0 or size % 32 or max(self.masks) >= size // 32:
            raise ValueError("invalid inline Solidity record extent")

    def value(self, cells, data, word):
        account = {"storage": {hex(slot): hex(raw) for slot, raw in cells.items()}}
        return self.layout.state(self.name, account, data, word)


def masks(kind):
    return kind.masks if isinstance(kind, Record) else {0: (1 << SCALARS[kind][2]) - 1}


def locations(paths, leaves):
    slots = {}
    for base, path in paths.items():
        for offset, mask in masks(leaves[path[0]]).items():
            slot = (base + offset) % 2**256
            descriptor = (path, offset, mask)
            if slot in slots and slots[slot] != descriptor:
                raise ValueError("different declared mapping cells overlap")
            slots[slot] = descriptor
    return slots


def checked_leaves(layout, mapping, slots, widths):
    leaves = {}
    for field, depth in mapping.items():
        entry = layout["storage"][field]
        if int(entry["slot"]) != slots[field] or int(entry["offset"]):
            raise ValueError("Solidity mapping placement differs from the source schema")
        layer = layout["types"][entry["type"]]
        for bits in widths[field]:
            if layer["encoding"] != "mapping":
                raise ValueError("expected a Solidity mapping layer")
            key = layout["types"][layer["key"]]
            n = 1 if key["label"] == "bool" else 8 * int(key["numberOfBytes"])
            if n != bits:
                raise ValueError("mapping key widths disagree")
            layer = layout["types"][layer["value"]]
        if depth != len(widths[field]):
            raise ValueError("incorrect mapping depth")
        if layer["encoding"] == "inplace" and "members" in layer:
            leaves[field] = Record(layout, layer)
            continue
        matched = [kind for kind, (label, _, n) in SCALARS.items()
                   if layer["encoding"] == "inplace" and layer["label"] == label
                   and 8 * int(layer["numberOfBytes"]) == n]
        if len(matched) != 1:
            raise ValueError("unexpected typed mapping leaf")
        leaves[field] = matched[0]
    return leaves


def padding(account, positions):
    spare = {}
    for addr, value in account.get("storage", {}).items():
        slot, raw = int(addr, 16), int(value, 16)
        if slot in positions:
            unused = raw & ~positions[slot][2]
            if unused:
                spare[slot] = unused
    return spare


def trie(leaves, widths, kind, word, natural, data, app):
    if isinstance(kind, Record):
        target = kind.name
    else:
        _, target, bits = SCALARS[kind]
        if target is None:
            target = app("Word", natural(bits))

    def insert(entries, levels):
        ty = target
        for n in reversed(levels[1:]):
            ty = app("storage_3a_Trie", natural(n), ty)
        groups = defaultdict(list)
        for keys, raw in entries:
            groups[keys[0]].append((keys[1:], raw))
        table = data("None")
        for key, children in sorted(groups.items()):
            if len(levels) > 1:
                value = insert(children, levels[1:])
            else:
                if len(children) != 1 or children[0][0]:
                    raise ValueError("duplicate or incomplete mapping path")
                raw = children[0][1]
                if isinstance(kind, Record):
                    value = kind.value(raw, data, word)
                elif kind == "Bool":
                    value = data("True")
                else:
                    value = word(raw, bits)
                    if kind in ("Bytes32", "I256"):
                        tag = "bytes32_3a_Bytes32" if kind == "Bytes32" else "signed_3a_Signed"
                        value = data(tag, value)
            table = app("storage_3a_Trie.put", natural(levels[0]), "-" + ty, "+" + table,
                        word(key, levels[0]), data("Some", value))
        return table

    if isinstance(kind, Record):
        return insert([(keys, cells) for keys, cells in leaves
                       if any(raw & kind.masks[slot] for slot, raw in cells.items())], widths)
    mask = (1 << bits) - 1
    return insert([(keys, raw & mask) for keys, raw in leaves if raw & mask], widths)
