"""Exercise internal calls through Register's public ABI and the native checker."""
import argparse
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "check-uniform-anchors.py"))
word, data, apps, BytePool = (helpers[k] for k in ("word", "data", "applications", "BytePool"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    parser.add_argument("--bendtt", required=True, type=Path)
    args = parser.parse_args()
    tenet, bendtt = args.tenet.resolve(), args.bendtt.resolve()
    source = (HERE / "fixtures/private-register.tenet").read_text()
    address, zero, nil = word(0, 160), word(0, 256), data("Nil")
    before = data("Register", word(9, 256), word(4, 256))
    def over(value, previous):
        return data("trace_3a_Over", data("Register", word(value, 256), word(previous, 256)), nil)

    failure = data("trace_3a_Stop", nil)
    # The last two selectors match private declarations. An external call
    # must follow the same unknown-selector path as any other missing method.
    cases = [
        ("71d6ddd6", 7, 0, over(16, 9)),
        ("71d6ddd6", 7, 5, failure),
        ("a06d083c", None, 6, over(15, 4)),
        ("b20eb4c4", 7, 0, failure),
        ("d5cc5a51", 8, 0, failure),
    ]
    with tempfile.TemporaryDirectory(prefix="tenet-private-actions-") as d:
        subject, book = Path(d) / "register.tenet", Path(d) / "register.bendtt"
        env = dict(os.environ, TENET_BENDTT=str(bendtt))
        env.pop("TENET_BEND", None)
        subject.write_text(source)
        subprocess.run([tenet, "prove", "--verdict", subject, "-o", book], env=env, check=True)
        pool = BytePool()
        with book.open("a") as out:
            for index, (selector, arg, value, expected) in enumerate(cases):
                calldata = bytes.fromhex(selector) + (b"" if arg is None else arg.to_bytes(32, "big"))
                frame = data("chain_3a_Env", address, word(value, 256), zero, zero, address, zero, data("False"))
                entry = apps("observed__entry", before, word(value, 256), frame, pool.bytes(calldata))
                pool.flush(out)
                out.write(f"Private{index} : {{{entry} == {expected} : (trace_3a_Run -Register)}} = {{==}}\n")
        subprocess.run([tenet, "kernel", book], env=env, check=True)
        subprocess.run([bendtt, book], check=True)
        for old, new, diagnostic in (
            ("self.bump(delta)", "self.current()", "unbound contract expression"),
            ("self.bump(delta)", "self.bump()", "invalid contract declaration"),
            ("self.bump(delta)", "self.bump(True{})", "native type check rejected"),
            ("self.previous := old", "self.bump(old)", "native live check rejected private.bump"),
        ):
            assert source.count(old) == 1
            subject.write_text(source.replace(old, new))
            bad = subprocess.run([tenet, "prove", "--check-only", subject], text=True, capture_output=True,
                                 env=dict(env, PATH="/nonexistent", HOME=d))
            if bad.returncode == 0 or diagnostic not in bad.stderr:
                raise ValueError(f"expected {diagnostic} for {new}, got {bad.stderr}")
    print("Both kernels checked the five external call outcomes. Four invalid private calls were refused.")


if __name__ == "__main__":
    main()
