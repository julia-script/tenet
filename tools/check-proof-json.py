#!/usr/bin/env python3
"""Exercise machine-readable proof obligations, scope, source spans and kernel status."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tenet = parser.parse_args().tenet.resolve()
    with tempfile.TemporaryDirectory(prefix="tenet-proof-json-") as temp:
        root = Path(temp)
        declaration = b"law echo:\r\n  for flag: Bool\r\n  {flag == flag : Bool}"
        laws = root / "LAWS.tenet"
        laws.write_bytes(b"import Base\r\n# \xc3\xa9\r\n" + declaration + b"\r\n")
        proof = root / "PROOF.tenet"
        imports = "import Base\nimport ./LAWS.tenet as L\n"
        fill = "def L.echo(flag): {==}"
        proof.write_text(imports + fill + "\n")

        def report(*flags, offline=False, code=0):
            env = os.environ.copy()
            if offline:
                env.pop("TENET_BEND", None)
                env["PATH"] = "/nonexistent"
            result = subprocess.run([tenet, "prove", "--json", *flags, proof],
                                    text=True, capture_output=True, env=env)
            assert result.returncode == code, (result.stdout, result.stderr)
            return json.loads(result.stdout)

        native = report("--check-only", offline=True)
        assert native["kernels"] == {"silk": "checked", "bendtt": "not_checked"}
        assert native["status"] == "checked"
        law, = native["obligations"]
        assert law["name"] == "echo" and law["status"] == "checked"
        source, = law["law_sources"]
        assert source["path"] == "LAWS.tenet"
        assert (source["start_line"], source["end_line"]) == (3, 5)
        assert laws.read_bytes()[source["start_byte"]:source["end_byte"]] == declaration
        selected = law["proof_source"]
        assert selected["path"] == "PROOF.tenet" and selected["start_line"] == 3
        assert proof.read_bytes()[selected["start_byte"]:selected["end_byte"]] == fill.encode()
        hypothesis, = law["hypotheses"]
        assert hypothesis["type"] == "Bool" and hypothesis["name"] in law["goal"]

        exported = root / "checked.bendtt"
        both = report("--verdict", "-o", str(exported))
        assert both["kernels"] == {"silk": "checked", "bendtt": "checked"}
        assert both["obligations"] == native["obligations"]
        original = exported.read_bytes()
        proof.write_text(imports)
        missing = report("--verdict", "-o", str(exported), code=1)
        assert missing["status"] == "incomplete"
        assert missing["obligations"][0]["proof_source"] is None
        assert missing["obligations"][0]["status"] == "incomplete"
        assert exported.read_bytes() == original

        laws.write_bytes(laws.read_bytes().replace(b"flag == flag", b"flag == True{}"))
        proof.write_text(imports + fill + "\n")
        bad = report("--check-only", code=1)
        assert bad["status"] == "rejected" and bad["kernels"]["silk"] == "rejected"
        assert bad["obligations"][0]["status"] == "rejected"
        assert bad["obligations"][0]["goal"] != law["goal"]

        # A named rule hides a dependent function telescope behind a
        # transparent definition. Preserve its original statement as well.
        laws.write_text("import Base\ndef Rule() -> Type: @x: Bool -> {x == x : Bool}\n"
                        "law named:\n  Rule()\n")
        proof.write_text(imports + "def L.named(): x => {==}\n")
        named = report("--check-only", offline=True)["obligations"][0]
        arg, = named["hypotheses"]
        assert "Rule" in named["statement"]
        assert arg["type"] == "Bool" and arg["name"] in named["goal"]


if __name__ == "__main__":
    main()
