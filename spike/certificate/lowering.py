"""Independent lowering experiment for the three S1 targets. All operands are EVM words."""
from eth_hash.auto import keccak

OP = dict(STOP=0x00, ADD=0x01, SUB=0x03, LT=0x10, GT=0x11, EQ=0x14, ISZERO=0x15,
          SHR=0x1c, BYTE=0x1a, KECCAK=0x20, CALLER=0x33, CALLVALUE=0x34,
          CALLDATALOAD=0x35, CALLDATASIZE=0x36, CODESIZE=0x38, CODECOPY=0x39,
          RETURNDATASIZE=0x3d, RETURNDATACOPY=0x3e, POP=0x50, MLOAD=0x51, MSTORE=0x52,
          SLOAD=0x54, SSTORE=0x55, JUMP=0x56, JUMPI=0x57, GAS=0x5a, JUMPDEST=0x5b,
          LOG2=0xa2, CALL=0xf1, RETURN=0xf3, REVERT=0xfd)


def selector(signature):
    return int.from_bytes(keccak(signature.encode())[:4], "big")


class Code:
    def __init__(self):
        self.raw = bytearray()
        self.labels = {}
        self.fixups = []

    def emit(self, expr):
        if isinstance(expr, int):
            width = (expr.bit_length() + 7) // 8
            self.raw.append(0x5f + width)
            self.raw.extend(expr.to_bytes(width, "big"))
        elif isinstance(expr, str):
            self.raw.append(OP[expr])
        elif expr[0] == "address":
            self.raw.append(0x61)
            self.fixups.append((len(self.raw), expr[1]))
            self.raw.extend(b"\0\0")
        else:
            operation, *args = expr
            for arg in reversed(args):
                self.emit(arg)
            self.emit(operation)

    def jump(self, label, condition=None):
        self.emit(("JUMP", ("address", label)) if condition is None else
                  ("JUMPI", ("address", label), condition))

    def label(self, name, executable=True):
        if name in self.labels:
            raise ValueError(name)
        self.labels[name] = len(self.raw)
        if executable:
            self.emit("JUMPDEST")

    def reject(self):
        self.label("bad")
        self.emit(("REVERT", 0, 0))

    def image(self):
        for index, label in self.fixups:
            self.raw[index:index + 2] = self.labels[label].to_bytes(2, "big")
        return bytes(self.raw)


def equal(a, b):
    return ("EQ", a, b)


def require(code, condition):
    code.jump("bad", ("ISZERO", condition))


def entry(code, signature, size=None):
    code.jump("bad", "CALLVALUE")
    if size is not None:
        require(code, equal("CALLDATASIZE", size))
    require(code, equal(("SHR", 224, ("CALLDATALOAD", 0)), selector(signature)))


def strict_call(code, target, value, offset, size):
    # A mismatched response never reaches either user continuation.
    code.emit(("CALL", "GAS", target, value, offset, size, 0, 0))
    code.jump("bad", ("GT", "RETURNDATASIZE", 4096))
    code.emit(("address", "resumed"))
    code.emit("JUMPI")
    code.emit(("RETURNDATACOPY", 0, 0, "RETURNDATASIZE"))
    code.emit(("REVERT", 0, "RETURNDATASIZE"))
    code.label("resumed")


def vault():
    code = Code()
    entry(code, "withdraw(uint256)", 36)
    value = ("CALLDATALOAD", 4)
    # Solidity mapping location is keccak(pad(caller) ++ pad(declaration slot)).
    code.emit(("MSTORE", 0, "CALLER"))
    code.emit(("MSTORE", 32, 1))
    code.emit(("MSTORE", 64, ("KECCAK", 0, 64)))
    slot = ("MLOAD", 64)
    old = ("MLOAD", 96)
    code.emit(("MSTORE", 96, ("SLOAD", slot)))
    code.jump("insufficient", ("GT", value, old))
    code.jump("underflow", ("GT", value, ("SLOAD", 0)))
    code.emit(("SSTORE", slot, ("SUB", old, value)))
    code.emit(("SSTORE", 0, ("SUB", ("SLOAD", 0), value)))
    strict_call(code, "CALLER", value, 0, 0)
    code.emit(("MSTORE", 0, value))
    topic = int.from_bytes(keccak(b"Withdrawn(address,uint256)"), "big")
    code.emit(("LOG2", 0, 32, topic, "CALLER"))
    code.emit("STOP")
    code.label("insufficient")
    code.emit(("MSTORE", 0, selector("Insufficient(uint256,uint256)") << 224))
    code.emit(("MSTORE", 4, old))
    code.emit(("MSTORE", 36, value))
    code.emit(("REVERT", 0, 68))
    code.label("underflow")
    code.emit(("MSTORE", 0, 0x4e487b71 << 224))
    code.emit(("MSTORE", 4, 0x11))
    code.emit(("REVERT", 0, 36))
    code.reject()
    return code.image()


def constructor():
    view = Code()
    entry(view, "read()", 4)
    view.emit(("MSTORE", 0, ("SLOAD", 0)))
    view.emit(("RETURN", 0, 32))
    view.reject()
    runtime = view.image()
    init = Code()
    require(init, equal("CODESIZE", ("ADD", ("address", "arguments"), 64)))
    init.emit(("CODECOPY", 0, ("address", "arguments"), 64))
    for slot, val in [(0, ("MLOAD", 0)), (1, ("MLOAD", 0)), (1, ("MLOAD", 32)),
                      (3, 2**256 - 1), (2, "CALLVALUE")]:
        init.emit(("SSTORE", slot, val))
    init.emit(("CODECOPY", 0, ("address", "runtime"), len(runtime)))
    init.emit(("RETURN", 0, len(runtime)))
    init.reject()
    init.label("runtime", False)
    init.raw.extend(runtime)
    init.label("arguments", False)
    return init.image(), runtime


def sum_bytes():
    code = Code()
    entry(code, "sum(bytes)")
    require(code, equal(("CALLDATALOAD", 4), 32))
    n = ("CALLDATALOAD", 36)
    code.jump("bad", ("GT", n, 4))
    code.jump("empty", ("ISZERO", n))
    require(code, equal("CALLDATASIZE", 100))
    require(code, ("ISZERO", ("CALLDATALOAD", ("ADD", 68, n))))
    i = ("MLOAD", 32)
    code.label("loop")
    code.emit(("MSTORE", 0, ("ADD", ("MLOAD", 0), ("BYTE", 0, ("CALLDATALOAD", ("ADD", 68, i))))))
    code.emit(("MSTORE", 32, ("ADD", i, 1)))
    code.jump("loop", ("LT", i, n))
    code.jump("done")
    code.label("empty")
    require(code, equal("CALLDATASIZE", 68))
    code.label("done")
    code.emit(("RETURN", 0, 32))
    code.reject()
    return code.image()
