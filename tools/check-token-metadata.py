#!/usr/bin/env python3
"""Check the metadata declarations of all three frozen sources at their ABI entries."""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
anchor = runpy.run_path(str(HERE / "check-uniform-anchors.py"))
word, data, apps, BytePool = (anchor[k] for k in ("word", "data", "applications", "BytePool"))
SUBJECTS = (("erc20/token.tenet", "My Token", "MTKN"),
            ("weth/weth.tenet", "Wrapped Ether", "WETH"),
            ("pair/pair.tenet", "Uniswap V2", "UNI-V2"))


def encoded_string(text):
    value = text.encode("utf-8")
    return (32).to_bytes(32, "big") + len(value).to_bytes(32, "big") + value + bytes(-len(value) % 32)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--bendtt", type=Path, required=True)
    parser.add_argument("--contracts", type=Path, required=True)
    args = parser.parse_args()
    tenet, bendtt = args.tenet.resolve(), args.bendtt.resolve()
    env = dict(os.environ, TENET_BENDTT=str(bendtt))
    env.pop("TENET_BEND", None)
    zero, address = word(0, 256), word(0, 160)
    frame = data("chain_3a_Env", address, zero, zero, zero, address, zero, data("False"))
    with tempfile.TemporaryDirectory(prefix="tenet-metadata-") as d:
        subject, book = Path(d) / "metadata.tenet", Path(d) / "metadata.bendtt"
        for filename, name, symbol in SUBJECTS:
            frozen = (args.contracts / filename).read_text()
            declarations = re.findall(r"(?m)^  view (?:name|symbol|decimals)\(\).*?$", frozen)
            assert len(declarations) == 3, filename
            source = "import Base\ncontract Metadata:\n" + "\n".join(declarations) + "\n"
            subject.write_text(source)
            subprocess.run([tenet, "prove", "--verdict", subject, "-o", book], check=True, env=env)
            outputs = (("06fdde03", encoded_string(name)), ("95d89b41", encoded_string(symbol)),
                       ("313ce567", (18).to_bytes(32, "big")))
            pool = BytePool()
            with book.open("a") as out:
                for i, (selector, output) in enumerate(outputs):
                    actual = apps("observed__entry", "empty__state", zero, frame, pool.bytes(bytes.fromhex(selector)))
                    expected = data("trace_3a_Over", "empty__state", pool.bytes(output))
                    pool.flush(out)
                    out.write(f"Metadata{i} : {{{actual} == {expected} : (trace_3a_Run -Metadata)}} = {{==}}\n")
            subprocess.run([tenet, "kernel", book], check=True, env=env)
            subprocess.run([bendtt, book], check=True)
        subject.write_text(source.replace("U8: 18", "U8: 256"))
        bad = subprocess.run([tenet, "prove", "--check-only", subject], capture_output=True,
                             text=True, env=dict(env, PATH="/nonexistent"))
        if bad.returncode == 0 or "invalid contract declaration" not in bad.stderr:
            raise ValueError("overflowing U8 metadata literal was not refused at its declaration")
    print("Both kernels checked all nine frozen ABI responses and the compiler refused U8 overflow.")


if __name__ == "__main__":
    main()
