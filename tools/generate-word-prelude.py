#!/usr/bin/env python3
"""Reproduce the checked BendTT dependencies of the native word and stateful source elaborators."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import library_instances
import foundation_source

ROOT = Path(__file__).resolve().parents[1]
SOURCE_MODULES = ("reply_bounds", "trace", "word_map", "surface", "accounts", "word_exact", "checked_words", "shifts", "division", "debits", "sums", "cancel", "algebra", "abi", "storage", "numbers", "boolean_abi", "map_words")
BASE_SHA256 = "88187bc8e1154f7db5687acf91d93394371470155417732a02aef5c5b8313d18"


def library_templates():
    """Authenticate the source-level forwarders of template arguments to checked core helpers."""
    rows = []
    for module, ext, public in [
        ("segments", "bend", "At"), ("segments", "bend", "Ready"),
        ("segments", "bend", "MoveRule"), ("runtime", "tenet", "construct_clear"),
        ("runtime", "tenet", "initial_clear"), ("runtime", "tenet", "initial"),
    ]:
        source = (ROOT / "base" / f"{module}.{ext}").read_text()

        def definition(name):
            match = re.search(r"^def " + name + r"\((.+?)(?:\n\n|\Z)", source, re.M | re.S)
            if not match:
                raise SystemExit(f"missing forwarding definition {module}.{name}")
            header, _, body = match[1].partition(":\n")
            binders = []
            start, depth = 0, 0
            for i, ch in enumerate(header):
                if depth == 0 and ch in ",)":
                    binders.append(header[start:i].strip())
                    start = i + 1
                    if ch == ")":
                        return binders, header[start:], body
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            raise SystemExit(f"malformed forwarding signature {module}.{name}")

        binders, result, body = definition(public)
        helper = public + "_body"
        helper_binders, helper_result, _ = definition(helper)
        names = [re.fullmatch(r"([~+\-]?)([A-Za-z_][A-Za-z0-9_]*):.+", x.strip(), re.S)
                 for x in binders]
        if any(x is None for x in names):
            raise SystemExit(f"unsupported forwarding signature {module}.{public}")
        count = sum(x[1] == "~" for x in names)
        if (not 0 < count < 10 or any(x[1] != "~" for x in names[:count])
                or len(helper_binders) != len(binders)
                or any(h not in ([v.replace("~","-",1),v[1:]] if v.startswith("~") else [v])
                       for h,v in zip(helper_binders,binders)) or helper_result != result
                or body.strip() != f"{helper}({','.join(x[2] for x in names)})"):
            raise SystemExit(f"{module}.{public} must forward its full signature and all arguments to {helper}")
        prefix = module + "_3a_"
        rows.append((prefix + public.replace("_", "__"), prefix + helper.replace("_", "__"), count))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bend", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    frontend = args.bend.resolve() / "bend2"
    if hashlib.sha256((frontend / "base.bend").read_bytes()).hexdigest() != BASE_SHA256:
        raise SystemExit("unexpected Bend Base revision")
    foundation = (ROOT / "base/foundation.tenet").read_text()
    foundation_source.check(foundation, (frontend / "base.bend").read_text())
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
    library_shapes = []
    public_names = []
    templates = library_templates()
    instances = []

    def export(roots, stateful=False, public_modules=(), extra_symbols=()):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            if stateful:
                for path in (ROOT / "base").iterdir():
                    if path.suffix in (".bend", ".tenet"):
                        (work / (path.stem + ".bend")).write_bytes(path.read_bytes().replace(b".tenet as", b".bend as"))
            originals, counts = library_instances.add_probes(work) if public_modules else ({}, {})
            (work / "roots.bend").write_text("\n".join(roots) + "\n")
            subprocess.run(["bun", frontend / "main.ts", "roots.bend", "-o", "roots.bendtt"], cwd=work, check=True)
            text = (work / "roots.bendtt").read_text()
            if public_modules:
                instances.extend(library_instances.recipes(text.strip().split("\n\n"), counts))
                for path, source in originals.items():
                    path.write_text(source)
                shapes = subprocess.check_output(["bun", ROOT / "tools/library-shapes.mjs", frontend,
                                                  work / "roots.bend", work / "names.txt"], cwd=work, text=True).splitlines()
                public_names.extend((work / "names.txt").read_text().splitlines())

        # Each blank-line-delimited block defines one externally checked symbol.
        blocks = text.strip().split("\n\n")
        if stateful:
            names = {block.split(" : ", 1)[0].removeprefix("opaque "): block for block in blocks}
            # The native frontend builds these two modules' own generic and
            # concrete bodies. Retain only specializations still called by
            # another archived library root.
            prefixes = tuple(module.replace("_", "__") + "_3a_" for module in public_modules
                             if module not in ("chain", "observations"))
            live = {name for name in names if name.startswith(("tenetProbe", *prefixes)) and "_3a_tenetSlot" not in name}
            for symbol in extra_symbols:
                if symbol not in names:
                    raise SystemExit(f"missing checked template body {symbol}")
                live.add(symbol)
            pending = list(live)
            while pending:
                body = names[pending.pop()].split(" : ", 1)[1]
                for token in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", body):
                    if token in names and token not in live:
                        live.add(token)
                        pending.append(token)
            blocks = [block for name, block in names.items() if name in live]
            if public_modules:
                library_shapes.extend(row for row in shapes if row.split()[0] in live)
        blocks = [block for block in blocks if not re.match(r"^tenetProbe\w+ :", block)]
        result = "\n\n".join(blocks) + "\n"
        if "tenetProbe" in result or "Word.add :" not in result:
            raise SystemExit("unexpected BendTT export")
        return result

    def fingerprints(modules):
        pending = list(modules)
        fingerprints = {}
        while pending:
            module = pending.pop()
            if module in fingerprints:
                continue
            candidates = list((ROOT / "base").glob(module + ".*"))
            if len(candidates) != 1:
                raise SystemExit("ambiguous or missing library source for " + module)
            body = candidates[0].read_bytes().replace(b".tenet as", b".bend as")
            fingerprints[module] = hashlib.sha256(body).hexdigest()
            pending.extend(re.findall(r"^import \./([^./]+)\.bend as", body.decode(), re.MULTILINE))
        return "".join(f"{digest} {name}.bend\n" for name, digest in sorted(fingerprints.items()))
    frame_modules = ["runtime", "trace", "abi", "chain", "numbers"]
    result = export(source)
    imports = ["import ./runtime.bend as R", "import ./abi.bend as A", "import ./trace.bend as F",
               "import ./chain.bend as C", "import ./boolean_abi.bend as BooleanABI"]
    frame_roots = [source[0], *imports, *source[1:],
        "def tenetProbeBoolean(v: Bool) -> Word(256n): BooleanABI.word(v)",
        "def tenetProbeDecodeBoolean(v: Word(256n)) -> Maybe<&2,Bool>: BooleanABI.decode(v)",
        "def tenetProbeEmptyArgs(-S: Data,x: Maybe<&2,List<&2,Word(256n)>>,ok: Bool,s: S) -> C.Tx(S,F.Bytes): R.empty_args(S,x,ok,s)",
        "def tenetProbeEmptyInit(-S: Data,d: F.Bytes,ok: Bool,f: @+v: Word(256n) -> S) -> C.Tx(S,F.Bytes): R.empty_constructor(S,d,ok,f)",
        "def tenetProbeRun(-S: Data,t: F.Run<S>) -> F.Run<S>: t",
        "def tenetProbePay(e: C.Env) -> Word(256n): C.pay(e)",
        "def tenetProbeFrozen(e: C.Env) -> Bool: R.frozen(e)",
        "def tenetProbeCaller(e: C.Env) -> F.Address: R.caller(e)",
        "def tenetProbeTimestamp(e: C.Env) -> Word(256n): R.timestamp(e)",
        "def tenetProbeHeight(e: C.Env) -> Word(256n): R.height(e)",
        "def tenetProbeSelf(e: C.Env) -> F.Address: R.address_of(e)",
        "def tenetProbeChain(e: C.Env) -> Word(256n): R.chain(e)",
        "def tenetProbeValueZero(w: Word(256n)) -> Bool: R.zero(w)",
        "def tenetProbeAddress(w: Word(256n)) -> Maybe<&2,F.Address>: R.address(w)",
        "def tenetProbeWide(w: F.Address) -> Word(256n): R.wide(w)",
        "def tenetProbeGate(-S: Data,ok: Bool,t: F.Run<S>) -> F.Run<S>: R.gate(S,ok,t)",
        "def tenetProbeResult(-S: Data,s: S,w: Word(256n)) -> F.Run<S>: R.result(S,s,w)",
        "def tenetProbeWords(n: Nat,x: F.Bytes) -> Maybe<&2,List<&2,Word(256n)>>: R.words(n,x)",
        "def tenetProbeTake(n: Nat,x: F.Bytes) -> Maybe<&2,A.Decoded<n>>: A.Abi.take(n,x)",
        "def tenetProbeEqual(a: U32,b: U32) -> Bool: U32.is_eq(a,b)",
        "def tenetProbeSelector(-T: Data,h: Maybe<&2,A.Decoded<4n>>,k: @+id: Word(32n) -> @+data: F.Bytes -> T,v: T) -> T: R.selector(T,h,k,v)",
        "def tenetProbeUnpack(-T: Data,h: Maybe<&2,List<&2,Word(256n)>>,k: List<&2,Word(256n)> -> T,v: T) -> T: R.unpack_words(T,h,k,v)",
        "def tenetProbeNext(-T: Data,h: List<&2,Word(256n)>,k: Word(256n) -> List<&2,Word(256n)> -> T,v: T) -> T: R.next_word(T,h,k,v)",
        "def tenetProbeEnd(-T: Data,h: List<&2,Word(256n)>,yes: T,no: T) -> T: R.end_words(T,h,yes,no)",
    ]
    proof_modules = ["segments", "observations", "affine_segments", "algebra", "cancel", "debits", "checked_words", "word_exact", "word_map",
                     "storage", "sums", "surface", "shifts", "boolean_abi", "reply_bounds"]
    proof_imports = [f"import ./{name}.bend as Library{i}" for i, name in enumerate(proof_modules)]
    proof = export([frame_roots[0], *proof_imports, *frame_roots[1:]], stateful=True,
                   public_modules=proof_modules+["numbers", "abi", "chain", "trace", "runtime"],
                   extra_symbols=[h for _, h, _ in templates])
    proof_versions = fingerprints(frame_modules+proof_modules)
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
    if foundation_source.remaining(result, foundation).strip():
        raise SystemExit("word dependency slice contains terms that were not compiled from Base source")
    source_prefixes = tuple(module.replace("_", "__") + "_3a_" for module in SOURCE_MODULES)
    ordinary = set()
    for filename in ("chain.bend", "observations.bend", "runtime.tenet"):
        module = Path(filename).stem
        source = (ROOT / "base" / filename).read_text()
        for kind, name, body in foundation_source.declarations(source):
            if module == "runtime" and re.match(r"def [\w.]+\(\s*~", body):
                continue
            key = module + "_3a_" + name.replace("_", "__")
            ordinary.add(key)
            if kind == "type":
                ordinary.add(key + ".arms")
    for filename, content in (
        ("library-instances.txt", "\n".join(instances) + "\n"),
        ("library-templates.txt", "".join(f"{public} {helper} {count}\n" for public, helper, count in templates)),
        ("library.bendtt", proof), ("library-sources.txt", proof_versions),
        ("library-patterns.txt", "\n".join(library_shapes) + "\n"),
        ("library-names.txt", "\n".join(public_names) + "\n"), ("base-names.txt", symbols),
    ):
        if filename.endswith(".bendtt"):
            content = foundation_source.remaining(content, foundation)
            blocks = [b for b in content.strip().split("\n\n") if not b.startswith(source_prefixes) and b.split(" : ", 1)[0] not in ordinary]
            # U32 literals are generated per constant. Keep those still referenced
            # by the residual book after removing the source-elaborated modules.
            literals = {value for block in blocks for value in
                        re.findall(r"\bU32\.lit\d+\b", block.split(" : ", 1)[1])}
            blocks = [b for b in blocks if not b.startswith("U32.lit")
                      or b.split(" : ", 1)[0] in literals]
            content = "\n\n".join(blocks) + "\n"
        if filename in ("library-names.txt", "library-patterns.txt"):
            content = "".join(line for line in content.splitlines(keepends=True) if not line.startswith(source_prefixes) and line.split()[0] not in ordinary)
        target = ROOT / "base/kernel" / filename
        if args.check:
            if target.read_text() != content:
                raise SystemExit(f"{filename} differs from the pinned frontend")
        else:
            target.write_text(content)


if __name__ == "__main__":
    main()
