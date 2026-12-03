#!/usr/bin/env python3
"""Check the exact natural-number arithmetic of the original Token balance and supply updates."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "spike/s2/contracts/erc20"
TOOLS = ROOT / "tools/erc20"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", required=True, type=Path)
    tool = parser.parse_args().tenet.resolve()
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    frozen = (SOURCE / "LAWS.tenet").read_text().split("\n\n", 2)
    declaration = "\n\n".join(frozen[:2]) + "\n"
    authors = (TOOLS / "supply.tenet.inc").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        env = {"HOME": tmp, "PATH": "/nonexistent", "TENET_BENDTT": verifier}
        (project / "erc20").mkdir()
        (project / "weth").mkdir()
        for name in ("word_bounds", "ledger_math"):
            shutil.copy(TOOLS / f"{name}.tenet", project / "erc20")
        shutil.copy(ROOT / "tools/weth/solvency.tenet", project / "weth")
        shutil.copy(SOURCE / "token.tenet", project)
        laws = project / "LAWS.tenet"
        laws.write_text(declaration + "import Tenet.Numbers as N\nimport Tenet.Frame as F\n" +
                        "import ./erc20/ledger_math.tenet as L\n" + authors)
        book = project / "supply.bendtt"
        command = [tool, "laws", "--core", project / "token.tenet", "-o", book]
        subprocess.run(command, cwd=project, env=env, check=True, stdout=subprocess.DEVNULL)
        artifact = book.read_bytes()
        for label in ("transfer__supply", "mint__supply", "burn__supply", "exact__add"):
            assert (label + " :").encode() in artifact, label
        for kernel in ([tool, "kernel", "--native", book], [verifier, book]):
            subprocess.run(kernel, cwd=project, env=env, check=True)
        source = project / "erc20/ledger_math.tenet"
        actual = source.read_text()
        for before, after, label in (
            ("credit(debit(m,src,n),dst,n)", "credit(m,dst,n)", "transfer__total"),
            ("Word.add(256n,M.get(m,dst),n)", "Word.sub(256n,M.get(m,dst),n)", "transfer__total"),
        ):
            assert before in actual
            source.write_text(actual.replace(before, after, 1))
            result = subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            assert result.returncode and label.encode() in result.stderr, result.stderr
            assert book.read_bytes() == artifact
        source.write_text(actual)
        claims = laws.read_text()
        before = "T.Token.write.supply(after,T.Token.write.balances"
        assert claims.count(before) == 1
        laws.write_text(claims.replace(before, "T.Token.write.supply(T.Token.read.supply(s),T.Token.write.balances"))
        result = subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        assert result.returncode and b"mint__supply" in result.stderr, result.stderr
        assert book.read_bytes() == artifact
        print("Both kernels proved bounded natural addition and supply preservation for transfer, mint and burn.")


if __name__ == "__main__":
    main()
