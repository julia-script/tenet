"""Check the reviewed Pair LP entry against Cancun execution of @uniswap/v2-core."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


FROZEN = "8209475de1be2c52838aaa4d87f63e251163d863dc6da5ff9e5a28c79040a426"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FROZEN:
        raise ValueError("expected the reviewed Pair source")
    source = raw.decode()
    lp = (source[:source.index("event Mint{")] +
          source[source.index("def add<"):source.index("def sqrt(")] +
          source[source.index("contract LiquidityPair:"):source.index("  action lock(")] +
          source[source.index("  action issue("):source.index("  action sendToken(")])
    root = Path(__file__).resolve().parent
    path = root / "uniswap-lp.json.gz"
    with gzip.open(path) as f:
        corpus = json.load(f)
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "lp.tenet"
        staged.write_text(lp)
        subprocess.run([sys.executable, root.parent / "check-uniform-anchors.py",
                        "--tenet", args.tenet, "--source", staged, "--corpus", path,
                        "--state", "LiquidityPair", "--fields", "13",
                        "--mapping", "1:1:1", "--mapping", "2:2:2",
                        "--constant-slot", "3:"+corpus["domainSeparator"], "--check-negative"], check=True)

        # Both reserves have the same declared type and different on-chain values.
        # A swapped getter remains well typed but fails the genuine three-word receipt.
        original = "(self.r0,self.r1,self.timestamp)"
        assert lp.count(original) == 1
        staged.write_text(lp.replace(original, "(self.r1,self.r0,self.timestamp)"))
        sys.path.insert(0, str(root.parent))
        helpers = runpy.run_path(str(root.parent / "check-uniform-anchors.py"))
        book = Path(directory) / "swapped.bendtt"
        helpers["export_observer"](args.tenet.resolve(), staged, Path(directory) / "mutant.tenet", book)
        index = corpus["labels"].index("getReserves")
        cases, _ = helpers["subject_frames"](corpus)
        mapping = {1: 1, 2: 2}
        paths = helpers["mapping_paths"](corpus, mapping)
        pool = helpers["BytePool"]()
        goal = helpers["proposition"](corpus, index, cases[index], "LiquidityPair", 13, mapping,
                                      paths, pool, constants={3: int(corpus["domainSeparator"], 16)})
        with book.open("a") as fp:
            pool.flush(fp)
            fp.write(goal)
        result = subprocess.run([args.tenet.resolve(), "kernel", book], capture_output=True, text=True)
        if result.returncode != 1 or f"rejected Anchor{index}" not in result.stderr:
            raise ValueError("swapped reserves did not fail their original receipt")
        print("Swapping the checked reserve getter's fields failed the getReserves receipt.")


if __name__ == "__main__":
    main()
