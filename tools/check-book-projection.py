#!/usr/bin/env python3
"""Change checked Math declarations and compare both bytecode and rejection boundaries."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--book", required=True, type=Path)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    book = args.book.read_text()

    def change(name, before, after):
        declarations = book.split("\n\n")
        i, = [i for i, d in enumerate(declarations) if d.startswith(name + " : ")]
        annotation, body = declarations[i].split(" =\n", 1)
        assert body.count(before) == 1, name
        declarations[i] = annotation + " =\n" + body.replace(before, after)
        return "\n\n".join(declarations)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        source, output = tmp / "spec.bendtt", tmp / "candidate.json"
        binary = tmp / "creation.bin", tmp / "runtime.bin"

        def run(*argv, expect=0, diagnostic=""):
            result = subprocess.run([tenet, *argv], capture_output=True, text=True)
            assert result.returncode == expect and diagnostic in result.stdout + result.stderr, result

        def lower(source_text):
            source.write_text(source_text)
            run("lower-book", source, "-o", output)
            image = json.loads(output.read_text())
            return [bytes.fromhex(image[key][2:]) for key in ("bytecode", "deployedBytecode")]

        original = lower(book)
        for file, data in zip(binary, original):
            file.write_bytes(data)
        changed = lower(change("action.double", "Word.add", "Word.sub"))
        assert original != changed
        run("validate-image", "--book", source, *binary, expect=1, diagnostic="bytecode refinement rejected")
        for file, data in zip(binary, changed):
            file.write_bytes(data)
        run("validate-image", "--book", source, *binary)
        # These are valid kernel terms. Their changes alter successful decoding
        # or replace the observed transaction with the deployment action.
        pure = "(((chain_3a_Tx.pure -Math) -trace_3a_Bytes) (.Nil,()))"
        false_law = ("\nDetachedStepLaw : ∀_v0:Call -> {(step _v0) == " + pure +
                     " : ((chain_3a_Tx Math) trace_3a_Bytes)} = λ_v0 => {==}\n")
        source.write_text(book + false_law)
        run("kernel", source, expect=1, diagnostic="type check rejected")
        detached = change("step", "((((uniform_3a_step -Math) -Call) method) _v0)", pure)
        for text,reason in [
            (change("dispatch_3a_finish", "(.Some,(_v1,()))", "(.None,())"), "unauthenticated library"),
            (detached + false_law, "unsupported entry"),
            (change("observed__entry", "(entry _v3)", "(init _v3)"), "unsupported entry"),
        ]:
            source.write_text(text)
            run("kernel", source)
            output.write_bytes(b"existing output")
            run("lower-book", source, "-o", output, expect=1, diagnostic=reason)
            assert output.read_bytes() == b"existing output"
            run("validate-image", "--book", source, *binary, expect=1, diagnostic=reason.split()[0])
    print("Checked book changes altered bytecode and refused mismatched library and observation roots.")


if __name__ == "__main__":
    main()
