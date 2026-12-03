"""Check source diagnostics for invalid uses, dependent guards and Boolean matches."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    binary = parser.parse_args().tenet.resolve()
    examples = Path(__file__).resolve().parents[1] / "examples"
    changes = [
        ("word-views/math.tenet", "double(+x", "double(x", "native live check rejected action.double", 5),
        ("word-views/math.tenet", "U256.add_wrap(x, x)", "U256.add_wrap(x, y)", "unbound contract expression", 6),
        ("guarded-init/cap.tenet", "accepted: U256.LE(requested,max)", "accepted: U256.LE(max,requested)",
         "native type check rejected continuation.init.s1", 13),
        ("bool/flags.tenet", "case True{}:", "case False{}:", "duplicate contract declaration or selector", 47),
        ("bool/flags.tenet", "      case True{}:\n        U256.one()\n", "", "invalid contract declaration", 46),
    ]
    env = os.environ.copy()
    env.pop("TENET_BEND", None)
    env["PATH"] = "/nonexistent"
    with tempfile.TemporaryDirectory(prefix="tenet-ill-typed-") as temp:
        bad = Path(temp) / "bad.tenet"
        for name, old, new, diagnostic, line in changes:
            source = (examples / name).read_text()
            if source.count(old) != 1:
                raise ValueError(f"expected one source mutation site in {name}")
            bad.write_text(source.replace(old, new))
            p = subprocess.run([binary, "prove", "--check-only", bad], env=env, capture_output=True, text=True)
            if p.returncode == 0 or f"{bad}:{line}: {diagnostic}" not in p.stderr or ".bend bytes " in p.stderr:
                raise ValueError(f"wrong diagnostic for {name}: {p.stderr}")
        # The longer original import changes staged byte offsets. The error in
        # a transitive source still points to its authored line under CRLF.
        helper = bad.with_name("a_long_project_dependency_name.tenet")
        helper.write_text("import Base\ndef example() -> Unit: Unit{}\n")
        subject = bad.with_name("arithmetic_implementation.tenet")
        original = (examples / "word-views/math.tenet").read_text()
        imported = (f"import ./{helper.name} as Helper\n\n"
                    + original.replace("U256.add_wrap(x, x)", "U256.add_wrap(x, y)"))
        subject.write_bytes(imported.replace("\n", "\r\n").encode())
        bad.write_text(f"import ./{subject.name} as Subject\nimport Base\ndef main() -> Unit: Unit{{}}\n")
        result = subprocess.run([binary, "prove", "--check-only", bad], env=env, capture_output=True, text=True)
        line = imported[:imported.index("U256.add_wrap(x, y)")].count("\n") + 1
        if not result.returncode or f"{subject}:{line}: unbound contract expression" not in result.stderr:
            raise ValueError(f"lost imported source location: {result.stderr}")

        register = (examples / "register/register.tenet").read_text()
        proof = """
def saved(s: Register) -> Word(256n): s.previous
def inspect(c: Call) -> Word(256n):
  match c:
    case Call.advance{x}: x
    case Call.credit{}: Word.zero(256n)
    case Call.current{}: Word.zero(256n)
    case Call.last{}: Word.zero(256n)
def previous_value(x: Word(256n),+y: Word(256n)) -> {saved(Register{x,y}) == y : Word(256n)}: {==}
def advance_amount(+x: Word(256n)) -> {inspect(Call.advance{x}) == x : Word(256n)}: {==}
"""
        def verify(text):
            bad.write_text(register + "\n" + text)
            return subprocess.run([binary, "prove", "--check-only", bad], env=env,
                                  capture_output=True, text=True)
        accepted = verify(proof)
        if accepted.returncode:
            raise ValueError(accepted.stderr)
        for old, new in [("s.previous", "s.missing"), ("Call.advance{x})", "Call.advance{})"),
                         ("s.previous", "s.value")]:
            rejected = verify(proof.replace(old,new))
            if rejected.returncode == 0:
                raise ValueError(f"accepted wrong contract proof: {new}")
    print(f"{len(changes)} invalid source programs and a transitive CRLF input rejected at their authored lines")


if __name__ == "__main__":
    main()
