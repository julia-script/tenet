"""Compare source-backed Tenet library bodies with the independent Bend frontend."""
import subprocess
import re

from foundation_source import declarations

MODULES = [
    ("numbers.bend", "Numbers", "N"),
    ("boolean_abi.tenet", "BoolABI", "B"),
    ("map_words.tenet", "Maps", "M"),
    ("storage.bend", "Storage", "S"),
    ("abi.bend", "ABI", "A"),
    ("algebra.bend", "Algebra", "Alg"),
    ("cancel.bend", "Cancel", "Can"),
    ("sums.bend", "Sums", "Su"),
    ("debits.bend", "Debits", "D"),
    ("chain.bend", "Chain", "C"),
    ("segments.bend", "Segments", "Seg"),
    ("affine_segments.bend", "AffineSegments", "Affine"),
    ("runtime.tenet", "Runtime", "RT"),
    ("observations.bend", "Observations", "O"),
    ("division.bend", "Division", "Div"),
    ("shifts.tenet", "Shifts", "Sh"),
    ("checked_words.tenet", "CheckedWords", "Ck"),
    ("word_exact.bend", "WordExact", "Ex"),
    ("reply_bounds.tenet", "ReplyBounds", "RB"),
    ("surface.tenet", "Surface", "Surf"),
    ("word_map.tenet", "WordMap", "WM"),
]


def probes(module, alias):
    text = module.read_text()
    source_declarations = list(declarations(text))
    aliases = {filename.split(".")[0]: probe for filename, _, probe in MODULES}
    imports = {local: aliases.get(name, local) for name, local in
               re.findall(r"^import \./(\w+)\.(?:bend|tenet) as (\w+)", text, flags=re.M)}
    names = {name for _, name, _ in source_declarations}
    for kind, _, body in source_declarations:
        if kind == "type":
            names.update(re.findall(r"^  (\w+)\{", body, flags=re.M))

    def qualify(match):
        value = match[0]
        if value in arguments:
            return value
        if value in names:
            return alias + "." + value
        head, dot, tail = value.partition(".")
        return imports[head] + dot + tail if dot and head in imports else value

    for kind, name, body in source_declarations:
        if kind == "type":
            parameters = re.match(r"^type [\w.]+(?:<([^>]*)>)? is", body)[1]
            ty = f"{alias}.{name}"
            prefix = ""
            if parameters:
                arguments = [x.split(":")[0].strip().lstrip("-+") for x in parameters.split(",")]
                ty += "<" + ",".join(arguments) + ">"
                prefix = parameters + ","
            yield name, f"({prefix}x: {ty}) -> {ty}: x"
            continue
        if re.match(r"def [\w.]+\(\s*~", body):
            continue
        signature, arguments = function_signature(body[len("def " + name):])
        signature = re.sub(r"[A-Za-z_][\w]*(?:\.[\w]+)*", qualify, signature)
        yield name, signature + f": {alias}.{name}({','.join(arguments)})"


def function_signature(text):
    """Extract a source function's telescope, including nested types and quantities."""
    start, depth, parameters = 1, 0, True
    arguments = []
    for j, ch in enumerate(text):
        if ch in "({<":
            depth += 1
        elif ch in ")}>":
            if ch == ">" and j and text[j-1] in "-=":
                continue
            depth -= 1
            if parameters and depth == 0:
                parameters = False
                if text[start:j].strip():
                    arguments.append(text[start:j].split(":")[0].strip().lstrip("+-"))
        elif parameters and ch == "," and depth == 1:
            arguments.append(text[start:j].split(":")[0].strip().lstrip("+-"))
            start = j+1
        elif ch == ":" and depth == 0:
            return text[:j], arguments
    raise ValueError(f"missing function body after {text[:80]}")



def compare(stem, root, directory, tenet, symbols, definitions, run):
    book = (directory / f"{stem}.bendtt").read_text()
    actual = definitions(book)
    expected = definitions((directory / f"{stem}-reference.bendtt").read_text())
    # Bend names each U32 literal. Silk emits the literal value directly.
    # Supply the reference constant when comparing a body that names it.
    comparisons = [f"{name} : {signature} =\n  {body.strip()}"
                   for name, (signature, body) in expected.items()
                   if re.fullmatch(r"U32\.lit\d+", name) and name not in actual]
    for i, name in enumerate(symbols):
        signature, body = expected[name]
        comparisons.append(f"libEq{i} : {{{actual[name][1].strip()} == {body.strip()} : {signature}}} =\n  {{==}}")
    combined = directory / f"{stem}-equality.bendtt"
    combined.write_text(book + "\n\n".join(comparisons) + "\n")
    run([tenet, "kernel", combined], directory)
    run([subprocess.check_output([tenet, "verifier", "--install"], text=True).strip(), combined], directory)


def check(root, directory, tenet, frontend, native_env, run, definitions):
    native_imports, reference_imports, wrappers, symbols = ["import Base"], ["import Base"], [], []
    native_imports.append("import Tenet.Frame as F")
    reference_imports.append("import ./trace.bend as F")
    for filename, public, alias in MODULES:
        module = root / "base" / filename
        local = module.with_suffix(".bend").name
        native_imports.append(f"import Tenet.{public} as {alias}")
        reference_imports.append(f"import ./{local} as {alias}")
        for name, wrapper in probes(module, alias):
            stem = module.stem.replace("_", "__") + "_3a_" + name.replace("_", "__")
            symbols.append(stem)
            wrappers.append(f"def probe{len(wrappers)}" + wrapper)
        for kind, name, _ in declarations(module.read_text()):
            if kind == "type":
                symbols.append(module.stem.replace("_", "__") + "_3a_" + name + ".arms")
    for module in (root / "base").glob("*"):
        if module.suffix in (".bend", ".tenet"):
            (directory / module.with_suffix(".bend").name).write_text(
                module.read_text().replace(".tenet as", ".bend as"))
    wrappers.extend([
        """def sparse(a: Maybe<&2,Unit>, b: Maybe<&2,Unit>) -> Bool:
  match a b:
    case Some{x} Some{y}: True{}
    case x y: False{}
def left_missing() -> {sparse(None{},Some{Unit{}}) == False{} : Bool}: {==}
def right_missing() -> {sparse(Some{Unit{}},None{}) == False{} : Bool}: {==}
def both_present() -> {sparse(Some{Unit{}},Some{Unit{}}) == True{} : Bool}: {==}""",
        "def amount() -> {N.Num.low(N.U256.num(N.U256.one())) == True{} : Bool}: {==}",
        "def flag() -> {B.decode(B.word(False{})) == Some{False{}} : Maybe<&2,Bool>}: {==}",
        "def missing() -> {S.child(Unit,False{},Some{S.OnlyRight{Unit{}}}) == None{} : Maybe<&2,Unit>}: {==}",
        "def exactly() -> {RB.fits(1n,Con{Word.zero(8n),Nil{}}) == True{} : Bool}: {==}",
        "def excess() -> {RB.fits(0n,Con{Word.zero(8n),Nil{}}) == False{} : Bool}: {==}",
        "def short() -> {A.Abi.word(Nil{}) == None{} : Maybe<&2,N.U256>}: {==}",
        "def erased() -> {M.get_word(1n,M.put_word(1n,None{},Word.zero(1n),Word.zero(256n)),"
        "Word.zero(1n)) == Word.zero(256n) : Word(256n)}: {==}",
    ])
    native = directory / "modules.tenet"
    reference = directory / "reference.bend"
    native.write_text("\n".join(native_imports + wrappers) + "\n")
    reference.write_text("\n".join(reference_imports + wrappers) + "\n")
    run([tenet, "prove", "--check-only", native], directory, native_env)
    run([tenet, "prove", "--verdict", native, "-o", "modules.bendtt"], directory)
    run(["bun", frontend / "main.ts", reference, "-o", "modules-reference.bendtt"], directory)
    compare("modules", root, directory, tenet, symbols, definitions, run)
    accounts = (root / "base/accounts.bend").read_text()
    # Accounts is an internal dependency. Check its entire original source as a root.
    aliases = {filename.split(".")[0]: public for filename, public, _ in MODULES}
    source = re.sub(r"^import \./(\w+)\.bend as", lambda m: f"import Tenet.{aliases[m[1]]} as",
                    accounts, flags=re.M)
    internal = directory / "accounts-native.tenet"
    internal.write_text(source)
    run([tenet, "prove", "--check-only", internal], directory, native_env)
    run([tenet, "prove", "--verdict", internal, "-o", "accounts.bendtt"], directory)
    run(["bun", frontend / "main.ts", "accounts.bend", "-o", "accounts-reference.bendtt"], directory)
    account_symbols = [name.replace("_", "__") for _, name, _ in declarations(accounts)]
    compare("accounts", root, directory, tenet, account_symbols, definitions, run)
    for source in [native, reference]:
        source.write_text(source.read_text().replace(
            "Some{S.OnlyRight{Unit{}}}) == None{}", "Some{S.OnlyRight{Unit{}}}) == Some{Unit{}}"))
    run([tenet, "prove", "--check-only", native], directory, native_env, False)
    run(["bun", frontend / "main.ts", reference, "--check-only"], directory, success=False)
    print(f"{len(symbols) + len(account_symbols)} open Tenet library definitions agree in both kernels")
