"""Describe checked, project-independent BendTT template bodies and their static parameters."""
import re

TEMPLATES = [("observations", "deployed"), ("affine_segments", "deployed")]
TOKENS = r"[A-Za-z_][A-Za-z0-9_.]*"


def add_probes(work):
    originals = {}
    counts = {}
    for module, name in TEMPLATES:
        path = work / (module + ".bend")
        source = path.read_text()
        originals[path] = source
        header = source.split(f"\ndef {name}(", 1)[1].split(":\n", 1)[0]
        params = []
        start = depth = 0
        for i, char in enumerate(header):
            if depth == 0 and char in ",)":
                param = header[start:i].strip()
                if not param.startswith("~"):
                    break
                params.append(param)
                start = i + 1
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
        counts[module, name] = len(params)
        # Each projection has exactly the template's static telescope. The pinned
        # exporter uses the same opaque parameters for these and its generic root.
        for i, param in enumerate(params):
            variable, domain = param[1:].split(":", 1)
            source += f"\ndef tenetSlot{i}({','.join(params)}) -> {domain}: {variable}\n"
        path.write_text(source)
    return originals, counts


def recipes(blocks, counts):
    names = {b.split(" : ", 1)[0].removeprefix("opaque "): b.split(" : ", 1)[1] for b in blocks}
    opaque = {b.split(" : ", 1)[0].removeprefix("opaque ") for b in blocks if b.startswith("opaque ")}
    rows = []
    for (module, name), count in counts.items():
        prefix = module.replace("_", "__") + "_3a_"
        root = prefix + name + ".q" + "v" * count
        slots = []
        for i in range(count):
            projection = names[prefix + f"tenetSlot{i}.q" + "v" * count].split(" =\n", 1)[1]
            refs = set(re.findall(TOKENS, projection)) & names.keys()
            if len(refs) != 1 or not refs <= opaque or "_7e_" not in next(iter(refs)):
                raise ValueError("expected a checked projection of one static argument")
            slots.append(next(iter(refs)))
        if len(set(slots)) != count:
            raise ValueError("expected distinct static arguments")
        refs, todo = {}, [root, *slots]
        while todo:
            key = todo.pop()
            if key in refs:
                continue
            if "_7e_" in key and key not in slots:
                raise ValueError(f"unaccounted opaque parameter {key}")
            # Concrete arguments replace the entire parameter body, including its model.
            terms = names[key].split(" =\n", 1)[0] if key in slots else names[key]
            refs[key] = set(re.findall(TOKENS, terms)) & names.keys()
            todo.extend(refs[key])
        dependent = set(slots)
        while True:
            more = {key for key, uses in refs.items() if uses & dependent} - dependent
            if not more:
                break
            dependent |= more
        if root not in dependent:
            raise ValueError("missing parameterized proof body")
        ordered = [key for key in names if key in dependent]
        rows.append("|".join((prefix + name, root, " ".join(slots), " ".join(ordered))))
    return rows
