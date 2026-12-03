"""Read unsigned scalar fields from a frozen solc storage layout."""
import re


def scalar_fields(layout, count, account):
    entries = layout["storage"]
    if len(entries) != count or account.get("transient"):
        raise ValueError("recorded Solidity layout does not match the uniform state")
    slots = {int(k, 16): int(v, 16) for k, v in account.get("storage", {}).items()}
    used = {}
    fields = []
    for field in entries:
        ty = layout["types"][field["type"]]
        size = int(ty["numberOfBytes"])
        width = size * 8
        offset = int(field["offset"]) * 8
        slot = int(field["slot"])
        if (ty["encoding"] != "inplace" or not re.fullmatch(r"uint[0-9]+|address", ty["label"])
                or ty["label"] not in (f"uint{width}", "address")
                or ty["label"] == "address" and width != 160
                or not 1 <= size <= 32 or not 0 <= offset <= 256 - width):
            raise ValueError(f"unsupported scalar storage layout: {field}")
        mask = ((1 << width) - 1) << offset
        if used.get(slot, 0) & mask:
            raise ValueError(f"overlapping Solidity layout at slot {slot}")
        used[slot] = used.get(slot, 0) | mask
        fields.append(((slots.get(slot, 0) & mask) >> offset, width))
    if any(value & ~used.get(slot, 0) for slot, value in slots.items()):
        raise ValueError("nonzero storage is outside the recorded scalar layout")
    return fields
