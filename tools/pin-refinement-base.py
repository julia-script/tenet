#!/usr/bin/env python3
"""Print canonical definition hashes for the vocabulary interpreted by scalar refinement.

Run on a reviewed native export. Roots include recognized decoder, initializer,
transaction and word constructors. Follow references in annotations and bodies.
"""

import hashlib
import re
import sys
from pathlib import Path

roots = """uniform_3a_entry uniform_3a_run uniform_3a_step runtime_3a_init
dispatch_3a_selected dispatch_3a_arm dispatch_3a_word dispatch_3a_account dispatch_3a_finish
runtime_3a_bytes Word.add Word.sub uniform_3a_write uniform_3a_emit runtime_3a_wide map__words_3a_get map__words_3a_put map__words_3a_Table
access_3a_require__le access_3a_fit checked__words_3a_add checked__words_3a_sub runtime_3a_prefix runtime_3a_panic""".split()
if "--available-send" in sys.argv:
    sys.argv.remove("--available-send")
    roots += """uniform_3a_send uniform_3a_try__send__stipend uniform_3a_guard Cmp.is__le Word.cmp
                map__words_3a_NestedTable dispatch_3a_load__word""".split()
    if "--typed-query" not in sys.argv:
        roots += ["dispatch_3a_load__account", "dispatch_3a_selected__or", "dispatch_3a_receive"]
if "--nested-maps" in sys.argv:
    sys.argv.remove("--nested-maps")
    roots = ["map__words_3a_nested__get", "map__words_3a_nested__put"]
if "--typed-query" in sys.argv:
    sys.argv.remove("--typed-query")
    roots += """uniform_3a_ask abi_3a_Abi.word runtime_3a_address__result access_3a_v1__word access_3a_v1__address
                numbers_3a_Word.low numbers_3a_Word.num trace_3a_Address""".split()
if "--optional-result" in sys.argv:
    sys.argv.remove("--optional-result")
    roots += """Bool.and checked__words_3a_div shifts_3a_left Word.mul uniform_3a_try__call Cmp.is__eq Cmp.is__ge Bool.not
                runtime_3a_byte__length access_3a_prefix__word dispatch_3a_encode__blob access_3a_reply__case access_3a_fit__or""".split()
if "--value-loop" in sys.argv:
    sys.argv.remove("--value-loop")
    roots = """Word.add Word.sub Word.mul Word.cmp Bool.pick Cmp.is__eq Cmp.is__le Cmp.is__ge
               Cmp.is__lt Cmp.is__gt shifts_3a_right access_3a_div__or""".split()
wrapper = "--transient-wrapper" in sys.argv
if wrapper:
    sys.argv.remove("--transient-wrapper")
transient = "--transient-source" in sys.argv
if transient:
    sys.argv.remove("--transient-source")
if "--v1-account" in sys.argv:
    sys.argv.remove("--v1-account")
    roots = ["dispatch_3a_v1__account"]
if "--word-order" in sys.argv:
    sys.argv.remove("--word-order")
    roots = ["Bool.and", "Bool.or", "Bool.not", "Cmp.is__eq", "Cmp.is__lt", "Cmp.is__le", "Cmp.is__gt", "Cmp.is__ge", "Word.cmp"]
if "--checked-multiply" in sys.argv:
    sys.argv.remove("--checked-multiply")
    roots = ["checked__words_3a_multiply"]
binary = "--binary-blob" in sys.argv
if binary:
    sys.argv.remove("--binary-blob")
records = {}
variants = {}
declarations = [
    decl for source in sys.argv[1:] for decl in Path(source).read_text().strip().split("\n\n")
]
for declaration in declarations:
    header, body = declaration.split(" =\n  ", 1)
    name, ty = header.split(" : ", 1)
    opaque = name.startswith("opaque ")
    name = name.removeprefix("opaque ")
    syntax = re.sub(r"(?<![A-Za-z0-9_])_v(\d+)\b", r"#\1", ty + "\n" + body)
    declaration = (("1" if opaque else "0") + syntax).encode()
    records.setdefault(name, declaration)
    variants.setdefault(name, set()).add(declaration)
if transient:
    reviewed = {row.split()[1] for row in (Path(__file__).resolve().parents[1] / "base/refinement/typed-query.sha256").read_text().splitlines()}
    roots = sorted(reviewed & records.keys()) + ["access_3a_TransientSlot"]
if wrapper:
    roots = ["access_3a_TransientSlot"]
previous = {}
if binary:
    # Preserve the reviewed optional-call definitions absent from a tree-shaken
    # Pair book, and authenticate each newly reachable helper from its export.
    rows = (Path(__file__).resolve().parents[1] / "base/refinement/optional-result.sha256").read_text().splitlines()
    previous = {name: digest for digest, name in (r.split() for r in rows)}
    roots = sorted(previous.keys() & records.keys()) + ["dispatch_3a_v1__account"]
pending = list(roots)
seen = set()
while pending:
    name = pending.pop()
    if name in seen:
        continue
    seen.add(name)
    refs = re.findall(rb"(?<![.\w])([A-Za-z_]\w*(?:\.\w+)*)", records[name][1:])
    pending.extend(t.decode() for t in refs if t.decode() in records)
for name in sorted(seen | previous.keys()):
    if name not in seen:
        print(previous[name], name, sep="  ")
        continue
    if len(variants[name]) != 1:
        raise ValueError(f"authenticated definition {name} differs between reviewed books")
    print(hashlib.sha256(records[name]).hexdigest(), name, sep="  ")
