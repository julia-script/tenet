"""Declaration identity for the Base sources compiled by the native frontend."""
import re

DECLARATION = re.compile(r"^(type|def|law) ([\w.]+)\b", re.MULTILINE)


def declarations(source):
    matches = list(DECLARATION.finditer(source))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        body = source[match.start():end]
        # A new top-level comment can separate declarations into sections.
        yield match[1], match[2], re.split(r"\n(?=#)", body)[0].rstrip()


def check(source, upstream):
    original = {(kind, name): body for kind, name, body in declarations(upstream)}
    for kind, name, body in declarations(source):
        if original.get((kind, name)) != body:
            raise ValueError(f"Base declaration {kind} {name} differs from pinned bend2/base.bend")


def remaining(text, source):
    replaced = set()
    for kind, source_name, body in declarations(source):
        name = source_name.replace("_", "__")
        replaced.add(name)
        if kind == "law":
            replaced.add(name + ".group")
        if kind == "type":
            replaced.add(name + ".arms")
            if "\n" not in body:
                replaced.add(name + ".efq")
    return "\n\n".join(block for block in text.rstrip("\n").split("\n\n")
                         if block.split(" : ", 1)[0] not in replaced) + "\n"
