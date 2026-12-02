#!/usr/bin/env python3
"""Reproduce the checked BendTT dependencies of the native word-source elaborator."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA256 = "88187bc8e1154f7db5687acf91d93394371470155417732a02aef5c5b8313d18"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bend", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    frontend = args.bend.resolve() / "bend2"
    if hashlib.sha256((frontend / "base.bend").read_bytes()).hexdigest() != BASE_SHA256:
        raise SystemExit("unexpected Bend Base revision")
    source = ["import Base", "def tenetProbeUnit(x: Unit) -> Unit: x",
              "def tenetProbeBool(x: Bool) -> Bool: x",
              "def tenetProbeZero(+n: Nat) -> Word(n): Word.zero(n)"]
    for op in ("inc", "not", "add", "sub", "mul", "and", "or", "xor"):
        more = op not in ("inc", "not")
        args_decl = "a: Word(n), b: Word(n)" if more else "a: Word(n)"
        operands = "a,b" if more else "a"
        source.append(f"def tenetProbe{op}(+n: Nat,{args_decl}) -> Word(n): Word.{op}(n,{operands})")
    source.extend([
        "def tenetProbeEmpty(x: Empty) -> Bool:\n  match x:",
        "def tenetProbeList(x: List<&2,Bool>) -> List<&2,Bool>: x",
        "def tenetProbeMaybe(x: Maybe<&2,Bool>) -> Maybe<&2,Bool>: x",
        "def tenetProbeFst(p: Bool & Bool) -> Bool: Pair.fst(Bool,Bool,p)",
        "def tenetProbeSnd(p: Bool & Bool) -> Bool: Pair.snd(Bool,Bool,p)",
        "def tenetProbeExists(p: &a: Bool -> {a == True{} : Bool}) -> Unit: Unit{}",
        "def tenetProbePick(-A: Type,flag: Bool,x: A,y: A) -> A: Bool.pick(A,flag,x,y)",
        "def tenetProbeLt(n: Nat,x: Word(n),y: Word(n)) -> Bool: Cmp.is_lt(Word.cmp(n,x,y))",
        "def tenetProbeEq(n: Nat,x: Word(n),y: Word(n)) -> Bool: Cmp.is_eq(Word.cmp(n,x,y))",
        "def tenetProbeShiftLeft(n: Nat,x: Word(n)) -> Word(n): Word.shl(n,x)",
        "def tenetProbeShiftRight(n: Nat,x: Word(n)) -> Word(n): Word.shr(n,x)",
    ])
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / "roots.bend").write_text("\n".join(source) + "\n")
        subprocess.run(["bun", frontend / "main.ts", "roots.bend", "-o", "roots.bendtt"], cwd=work, check=True)
        text = (work / "roots.bendtt").read_text()
    # The exporter writes one top-level definition per blank-line-delimited block.
    blocks = [block for block in text.strip().split("\n\n") if not re.match(r"^tenetProbe\w+ :", block)]
    result = "\n\n".join(blocks) + "\n"
    if "tenetProbe" in result or "Word.add :" not in result:
        raise SystemExit("unexpected BendTT export")
    # The core dependency slice omits unused Base declarations. The surface
    # parser still reserves their names, with separate tables for constructors
    # and top-level functions, laws and datatypes.
    symbols = subprocess.check_output([
        "bun", "-e",
        "const B=await import(process.argv[1]); const book=B.book_nil(); "
        "await B.book_load(book,process.argv[2],'',new Map()); "
        "for(const [tag,table] of [['c',book.ctrs],['t',book.tlds]]) "
        "for(const name of Object.keys(table).sort()) console.log(tag+' '+name);",
        str(frontend / "bend.ts"), str(frontend / "base.bend"),
    ], text=True)
    for filename, content in (("words.bendtt", result), ("base-names.txt", symbols)):
        target = ROOT / "base/kernel" / filename
        if args.check:
            if target.read_text() != content:
                raise SystemExit(f"{filename} differs from the pinned frontend")
        else:
            target.write_text(content)


if __name__ == "__main__":
    main()
