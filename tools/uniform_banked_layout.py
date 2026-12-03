"""Project Solidity scalar and struct storage into the source record."""
import re


class Layout:
    def __init__(self, layout, transient):
        self.types = layout["types"]
        self.fields = [(False, member) for member in layout["storage"]]
        for index, slot, offset, type_id in transient:
            if not 0 <= index <= len(self.fields) or type_id not in self.types:
                raise ValueError("invalid transient field declaration")
            self.fields.insert(index, (True, {"slot": slot, "offset": offset, "type": type_id}))
        self.used = {}
        for bank, member in self.fields:
            self._members(bank, member, 0)

    def _members(self, bank, member, base):
        slot = int(member["slot"]) + base
        if not 0 <= int(member["slot"]) < 1 << 256 or not 0 <= slot < 1 << 256:
            raise ValueError("invalid Solidity slot")
        desc = self.types[member["type"]]
        if desc["encoding"] != "inplace":
            raise ValueError("expected an inline Solidity layout")
        if "members" in desc:
            if member["offset"] != 0:
                raise ValueError("unexpected packed Solidity struct")
            for item in desc["members"]:
                self._members(bank, item, slot)
            return
        size, offset = int(desc["numberOfBytes"]), int(member["offset"])
        if not 0 < size <= 32 or not 0 <= offset <= 32-size:
            raise ValueError("invalid Solidity scalar placement")
        mask = ((1 << (size*8)) - 1) << (offset*8)
        key = bank, slot
        if self.used.get(key, 0) & mask:
            raise ValueError(f"overlapping Solidity fields at {key}")
        self.used[key] = self.used.get(key, 0) | mask

    def _value(self, account, bank, member, base, data, word):
        slot = int(member["slot"]) + base
        desc = self.types[member["type"]]
        label = desc["label"]
        if "members" in desc:
            tag = label.removeprefix("struct ").rsplit(".", 1)[-1]
            if not re.fullmatch(r"[A-Za-z_]\w*", tag):
                raise ValueError("invalid Solidity struct name")
            return data(tag, *(self._value(account, bank, item, slot, data, word) for item in desc["members"]))
        cells = account.get("transient" if bank else "storage", {})
        bits = int(desc["numberOfBytes"]) * 8
        value = (int(cells.get(hex(slot), "0x0"), 16) >> (int(member["offset"]) * 8)) & ((1 << bits) - 1)
        if label == "bool" and bits == 8:
            return data("True" if value else "False")
        if label == "int256" and bits == 256:
            return data("signed_3a_Signed", word(value, bits))
        if label == "bytes32" and bits == 256:
            return data("bytes32_3a_Bytes32", word(value, bits))
        if label == f"uint{bits}" or (label == "address" and bits == 160):
            return word(value, bits)
        raise ValueError(f"unsupported Solidity scalar {label}")

    def state(self, name, account, data, word):
        fields = []
        for bank, member in self.fields:
            value = self._value(account, bank, member, 0, data, word)
            fields.append(data("access_3a_TransientSlot", value) if bank else value)
        return data(name, *fields)

    def padding(self, account):
        residual = {}
        for bank, name in [(False, "storage"), (True, "transient")]:
            for address, value in account.get(name, {}).items():
                key = bank, int(address, 16)
                unused = int(value, 16) & ~self.used.get(key, 0)
                if unused:
                    residual[key] = unused
        return residual
