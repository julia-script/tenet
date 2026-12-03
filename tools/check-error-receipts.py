#!/usr/bin/env python3
"""Verify ordered error payloads against the public entry and its declared ABI."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        shutil.copytree(ROOT / "tools/fixtures/error-receipts", project, dirs_exist_ok=True)
        env = {"HOME": tmp, "PATH": "/nonexistent", "TENET_BENDTT": independent}
        book = project / "fee.bendtt"
        command = [tool, "prove", "--verdict", "PROOF.tenet", "-o", book]
        subprocess.run(command, env=env, cwd=project, check=True)
        saved = book.read_bytes()
        for definition in (b"row.save :", b"ensures.save :", b"execution.stretches :", b"execution.observations :"):
            assert definition in saved, definition
        laws = project / "LAWS.tenet"
        original = laws.read_text()
        error = "Abi.error(G.FeeRejected{ctx.caller,ctx.value})"
        for false in ("0x", "Abi.panic(0x11)", "Abi.error(G.FeeRejected{ctx.caller,next})",
                      "Abi.error(G.FeeRejected{ctx.value,ctx.caller})", "Abi.error(G.FeeRejected{ctx.caller})",
                      "Abi.error(G.Unknown{ctx.caller,ctx.value})", "Abi.error(X.FeeRejected{ctx.caller,ctx.value})"):
            laws.write_text(original.replace(error, false))
            result = subprocess.run(command, cwd=project, env=env, capture_output=True)
            assert result.returncode and book.read_bytes() == saved, false
        rows = original.splitlines(keepends=True)
        i = next(i for i, row in enumerate(rows) if error in row)
        rows[i], rows[i + 1] = rows[i + 1], rows[i]
        laws.write_text("".join(rows))
        result = subprocess.run(command, cwd=project, env=env, capture_output=True)
        assert result.returncode and book.read_bytes() == saved
    print("Verified the declared Address/U256 custom error, its first-match precedence, and eight rejected alternatives.")


if __name__ == "__main__":
    main()
