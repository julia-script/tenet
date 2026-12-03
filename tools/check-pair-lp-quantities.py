"""Verify each quantity needed by the original Pair's LP-token methods."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PRIOR_LP = "19db57a7be648d99afabf9f2d27bcd84baef4ab2fb8808830063f8e036abf13f"


def lp_source(source):
    """Keep the original declarations for LP balances, approvals, transfers and views."""
    return (source[:source.index("event Mint{")] +
            source[source.index("def add<"):source.index("def sqrt(")] +
            source[source.index("contract LiquidityPair:"):source.index("  action lock(")] +
            source[source.index("  action issue("):source.index("  action sendToken(")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet",type=Path,required=True)
    args = parser.parse_args()
    source = (ROOT/"spike/s2/contracts/pair/pair.tenet").read_text()
    section = lp_source(source)
    # Later independently reviewed changes to interfaces and liquidity actions
    # do not change the original LP declarations or this twelve-marker check.
    lp_declarations = section[section.index("event Transfer{"):]
    prior_lp = re.sub(r"\+(?=\w)", "", lp_declarations)
    assert hashlib.sha256(prior_lp.encode()).hexdigest() == PRIOR_LP
    targets = (["private.issue"]*2 + ["private.destroy"]*2 + ["private.move"]*3 +
               ["action.approve"]*2 + ["action.transferFrom"]*3)
    offsets = [m.start() for m in re.finditer(r"\+(?=\w)",section)]
    assert len(offsets) == len(targets)
    tool = args.tenet.resolve()
    native = dict(os.environ,PATH="/nonexistent")
    native.pop("TENET_BEND",None)
    with tempfile.TemporaryDirectory() as d:
        path, book = Path(d)/"lp.tenet", Path(d)/"lp.bendtt"
        path.write_text(section)
        subprocess.run([tool,"prove","--check-only",path],check=True,env=native)
        subprocess.run([tool,"prove","--verdict",path,"-o",book],check=True)
        for at, symbol in zip(offsets,targets):
            path.write_text(section[:at]+section[at+1:])
            result = subprocess.run([tool,"prove","--check-only",path],env=native,capture_output=True,text=True)
            assert result.returncode == 1 and "native live check rejected "+symbol in result.stderr, result
    print("Both kernels checked the LP-token source slice. All twelve one-marker reversions failed.")


if __name__ == "__main__":
    main()
