"""Check the named affine Reply consumers and their exact ABI decoding outcomes."""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

TOOLS = Path(__file__).resolve().parent
SOURCE = TOOLS.parent / "examples/reply-helpers/recorder.tenet"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    args = parser.parse_args()
    binary = args.tenet.resolve()
    terms = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
    pool = terms["BytePool"]()
    offline = dict(os.environ, PATH="/nonexistent")
    offline.pop("TENET_BEND", None)
    original = SOURCE.read_text()
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        book = folder / "examples.bendtt"
        subprocess.run([binary, "prove", "--check-only", SOURCE], env=offline, check=True)
        subprocess.run([binary, "prove", "--verdict", SOURCE, "-o", book], check=True)
        values = [
            ("decode", "Good", b"short", 1), ("decode", "Good", (93).to_bytes(32, "big"), 93),
            ("decode", "Bad", bytes(32), 0), ("status", "Good", bytes(32), 2),
            ("status", "Good", (1).to_bytes(32, "big"), 2), ("status", "Good", bytes(33), 1),
            ("classify", "Bad", b"abc", 3), ("classify", "Good", b"abc", 1),
            ("acknowledge", "Good", b"", 42), ("acknowledge", "Bad", b"", 42),
        ]
        with book.open("a") as out:
            for i, (name, tag, payload, expected) in enumerate(values):
                reply = terms["data"]("trace_3a_" + tag, pool.bytes(payload))
                pool.flush(out)
                target = terms["word"](expected, 256)
                out.write(f"ReplyArm{i} : {{(reply__helper.{name} {reply}) == {target} : numbers_3a_U256}} = {{==}}\n")
        subprocess.run([binary, "kernel", book], check=True)
        helpers = original[original.index("def decode("):original.index("contract Recorder:")]
        (folder / "consumers.tenet").write_text("import Base\n\n" + helpers)
        source = original.replace(helpers, "").replace("import Base", "import Base\nimport ./consumers.tenet as C")
        source = re.sub(r"(<- )(classify|decode|status|acknowledge)\(reply\)", r"\1C.\2(reply)", source)
        candidate = folder / "subject.tenet"
        candidate.write_text(source)
        subprocess.run([binary, "prove", "--check-only", candidate], env=offline, check=True)
        candidate.write_text("import Base\nimport Tenet.Frame as F\nimport Tenet.Numbers as N\n"
                             "import ./consumers.tenet as C\ndef sample(r: F.Reply) -> N.U256: C.decode(r)\n")
        subprocess.run([binary, "prove", "--check-only", candidate], env=offline, check=True)
        unchanged = "      marker: U256 <- classify(reply)\n      self.observed := marker"
        explicit = "  match reply:\n    case Good{data}: 42\n    case Bad{reason}: 42"
        controls = [
            ("discarded by helper", explicit, "  42", "invalid contract declaration"),
            ("missing arm", explicit, "  match reply:\n    case Good{data}: 42", "invalid contract declaration"),
            ("repeated arm", explicit, explicit + "\n    case Good{data}: 42", "duplicate"),
            ("discarded raw call", unchanged, "      self.observed := U256.zero()", "unsupported contract construct"),
            ("raw reply used twice", unchanged, "      first: U256 <- classify(reply)\n" + unchanged, "unsupported contract construct"),
        ]
        for label, old, new, why in controls:
            if original.count(old) != 1:
                raise ValueError(f"ambiguous original for {label}")
            candidate.write_text(original.replace(old, new))
            result = subprocess.run([binary, "prove", "--check-only", candidate], env=offline, text=True, capture_output=True)
            if result.returncode != 1 or why not in result.stderr:
                raise ValueError(f"{label} did not fail in the expected check: {result.stderr}")
    print("Verified ten exact named reply results, local and imported consumers, plus five rejected changes.")


if __name__ == "__main__":
    main()
