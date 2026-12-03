"""Emit the source, bytecode and proof for sequences of whole-slot constructor writes."""
import json
from pathlib import Path

HEADER = """import Base
import ./opcodes.bend as E
import ../../base/uniform.bend as U
import ../../base/chain.bend as C
import ../../base/trace.bend as F
import ../../base/numbers.bend as N

def empty() -> N.U256: Word.zero(256n)
def env(v: N.U256) -> C.Env:
  C.Env{Word.zero(160n),v,empty(),empty(),Word.zero(160n),empty(),False{}}
"""


def cons(xs, end="Nil{}"):
    for x in reversed(xs):
        end = f"Con{{{x},{end}}}"
    return end


def raw(data):
    return cons([f"E.octet({x})" for x in data])


def word(n):
    return f"E.byte_word(E.octet({n}))" if n else "empty()"


def compile_term(name, writes):
    lines, pieces = [HEADER], []
    def push(n):
        if not isinstance(n, int) or not 0 <= n <= 255:
            raise ValueError(f"scalar argument {n} outside PUSH1 fragment")
        return (bytes((0x60, n)), "one", word(n), n) if n else (b"\x5f", "zero", "empty()", 0)
    term = "C.Tx.pure(E.Slots,F.Bytes,Nil{})"
    for row in reversed(writes):
        key, value = row["slot"], row["value"]
        if value == "payment":
            read = "U.environment(E.Slots,N.U256,C.pay)"
        else:
            read = f"C.Tx.pure(E.Slots,N.U256,{word(value)})"
        term = (f"C.Tx.bind(E.Slots,N.U256,F.Bytes,{read},x => C.Tx.bind(E.Slots,Unit,F.Bytes,"
                f"U.write(E.Slots,s => Con{{E.Cell{{{word(key)},x}},s}}),_ => {term}))")
    lines.append(f"def action() -> C.Tx(E.Slots,F.Bytes): {term}")
    for row in writes:
        pieces.append((b"\x34", "value", "v", None) if row["value"] == "payment" else push(row["value"]))
        pieces.extend([push(row["slot"]), (b"\x55", "store", None, None)])
    pieces.append((b"\x00", "stop", None, None))
    binary = b"".join(b for b, _, _, _ in pieces)
    stack, journal, free, proofs = [], "s", 2, []
    def room(n):
        return "1n+" * n + "room"
    for i, (data, instruction, pushed, arg) in enumerate(pieces):
        tail = b"".join(b for b, _, _, _ in pieces[i+1:])
        code = raw(data + tail)
        frame = f"E.Running{{{code},{cons(stack)},{journal},v,{room(free)},False{{}}}}"
        lines.append(f"def frame{i}(+s: E.Slots,+v: N.U256,room: Nat) -> E.Machine: {frame}")
        if pushed is not None:
            free -= 1
            args = [raw(tail), cons(stack), journal, "v", room(free), "False{}"]
            if instruction == "one":
                args.insert(0, f"E.octet({arg})")
            proof = f"E.push_{instruction}({','.join(args)})"
            stack.insert(0, pushed)
        elif instruction == "store":
            key, value, *stack = stack
            proof = f"E.write_slot({key},{value},{raw(tail)},{cons(stack)},{journal},v,{room(free)})"
            journal = f"Con{{E.Cell{{{key},{value}}},{journal}}}"
            free += 2
        else:
            proof = f"E.stop({raw(tail)},{cons(stack)},{journal},v,{room(free)},False{{}})"
        proofs.append(proof)
    assert not stack and free == 2
    lines.append(f"def expected(+s: E.Slots,+v: N.U256) -> E.Machine: E.Stopped{{{journal}}}")
    count = len(proofs)
    for i in reversed(range(count)):
        after = f"frame{i+1}(s,v,room)" if i+1 < count else "expected(s,v)"
        rest = f"proof{i+1}(s,v,room)" if i+1 < count else "{==}"
        lines.append(f"def proof{i}(+s: E.Slots,+v: N.U256,+room: Nat) -> "
                     f"{{E.run({count-i}n,frame{i}(s,v,room)) == expected(s,v) : E.Machine}}:\n"
                     f"  E.follow({count-i-1}n,frame{i}(s,v,room),{after},expected(s,v),{proofs[i]},{rest})")
    # The comparison refers to U.run of the source action. The kernel must
    # convert it to the projected final journal actually proved above.
    lines.append(f"def certified(+s: E.Slots,+v: N.U256,+room: Nat) -> "
                 f"{{E.run({count}n,frame0(s,v,room)) == E.projected(U.run(E.Slots,action(),env(v),s,v)) : E.Machine}}:\n"
                 "  proof0(s,v,room)")
    if name == "payable_write":
        broken = bytearray(binary)
        # Delete the store instruction at its decoded boundary, leaving a
        # successful STOP with two unused stack items. Both machines terminate.
        broken.pop(sum(len(p[0]) for p in pieces[:2]))
        key = word(writes[0]["slot"])
        lines.append(f"def wrong() -> E.Machine: E.run({count}n,E.Running{{{raw(broken)},Nil{{}},Nil{{}},{word(1)},1024n,False{{}}}})")
        lines.append(f"def intended() -> E.Machine: E.projected(U.run(E.Slots,action(),env({word(1)}),Nil{{}},{word(1)}))")
        lines.append(f"def refutation(h: {{wrong() == intended() : E.Machine}}) -> Empty:\n"
                     f"  %h : E.clear_bit(E.at(_,{key}))\n  Unit{{}}")
    return "\n\n".join(lines) + "\n", binary


def generate(work, terms):
    for name, writes in json.loads(terms.read_text()).items():
        source, binary = compile_term(name, writes)
        (work / (name + ".bend")).write_text(source)
        (work / (name + ".bin")).write_bytes(binary)
        yield name, len(writes)
