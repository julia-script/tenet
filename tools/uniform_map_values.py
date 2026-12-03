"""Build canonical typed tries directly from saved Solidity storage slots."""
from collections import defaultdict

SCALARS = {
    "U256": ("uint256", None, 256),
    "Bool": ("bool", "Bool", 8),
    "Address": ("address", "trace_3a_Address", 160),
    "I256": ("int256", "signed_3a_I256", 256),
    "Bytes32": ("bytes32", "bytes32_3a_Bytes32", 256),
}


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
        matched = [kind for kind, (label, _, n) in SCALARS.items()
                   if layer["encoding"] == "inplace" and layer["label"] == label
                   and 8 * int(layer["numberOfBytes"]) == n]
        if len(matched) != 1 or depth != len(widths[field]):
            raise ValueError("unexpected typed mapping leaf")
        leaves[field] = matched[0]
    return leaves


def padding(account, paths, leaves):
    spare = {}
    for addr, value in account.get("storage", {}).items():
        slot, raw = int(addr, 16), int(value, 16)
        if slot in paths and paths[slot][0] in leaves:
            bits = SCALARS[leaves[paths[slot][0]]][2]
            if raw >> bits:
                spare[slot] = raw >> bits
    return spare


def trie(leaves, widths, kind, word, natural, data, app):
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
                if kind == "Bool":
                    value = data("True")
                else:
                    value = word(raw, bits)
                    if kind in ("Bytes32", "I256"):
                        tag = "bytes32_3a_Bytes32" if kind == "Bytes32" else "signed_3a_Signed"
                        value = data(tag, value)
            table = app("storage_3a_Trie.put", natural(levels[0]), "-" + ty, "+" + table,
                        word(key, levels[0]), data("Some", value))
        return table

    mask = (1 << bits) - 1
    return insert([(keys, raw & mask) for keys, raw in leaves if raw & mask], widths)
