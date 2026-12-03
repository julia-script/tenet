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
        ("word-views/math.tenet", "double(+x", "double(x", "native live check rejected action.double"),
        ("word-views/math.tenet", "U256.add_wrap(x, x)", "U256.add_wrap(x, y)", "unbound contract expression"),
        ("guarded-init/cap.tenet", "accepted: U256.LE(requested,max)", "accepted: U256.LE(max,requested)",
         "native type check rejected action.init"),
        ("bool/flags.tenet", "case True{}:", "case False{}:", "duplicate contract declaration or selector"),
        ("bool/flags.tenet", "      case True{}:\n        U256.one()\n", "", "invalid contract declaration"),
    ]
    env = os.environ.copy()
    env.pop("TENET_BEND", None)
    env["PATH"] = "/nonexistent"
    with tempfile.TemporaryDirectory(prefix="tenet-ill-typed-") as temp:
        bad = Path(temp) / "bad.tenet"
        for name, old, new, diagnostic in changes:
            source = (examples / name).read_text()
            if source.count(old) != 1:
                raise ValueError(f"expected one source mutation site in {name}")
            bad.write_text(source.replace(old, new))
            p = subprocess.run([binary, "prove", "--check-only", bad], env=env, capture_output=True, text=True)
            if p.returncode == 0 or diagnostic not in p.stderr or "module0.bend bytes " not in p.stderr:
                raise ValueError(f"wrong diagnostic for {name}: {p.stderr}")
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
    print(f"{len(changes)} invalid source programs rejected at the original byte spans")


if __name__ == "__main__":
    main()
