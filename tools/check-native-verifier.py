#!/usr/bin/env python3
"""Exercise the published checker without tools on PATH or an accessible network."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenet", type=Path)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    exe = args.tenet.resolve()
    content = args.kernel.read_bytes()
    machine = {"arm64": "aarch64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    lock = json.loads((ROOT / "runtime/verifiers.json").read_text())
    digest = lock["sha256"][f"{machine}-{platform.system().lower()}"]
    assert hashlib.sha256(content).hexdigest() == digest
    with tempfile.TemporaryDirectory() as temporary:
        home = Path(temporary)
        # This path is relative to the project. The supplied copy has no execute bit.
        override = home / "supplied checker"
        override.write_bytes(content)
        override.chmod(0o400)
        env = {"HOME": str(home), "PATH": "", "TENET_BENDTT": override.name}
        proof = ROOT / "examples/register/PROOF.tenet"
        artifact = home / "release.json"

        def run(*args, ok=True):
            result = subprocess.run([exe, *args], cwd=home, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, timeout=180)
            assert (result.returncode == 0) == ok, (result.stdout, result.stderr)
            return result

        receipt = "Lean-built BendTT checked book"
        assert run("prove", "--check-only", proof).stderr.count(receipt) == 0
        assert run("prove", "--verdict", proof).stderr.count(receipt) == 1
        assert run("build", "--release", proof, "-o", artifact).stderr.count(receipt) == 2
        old = artifact.read_bytes()
        assert json.loads(old)["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        assert not (home / ".cache").exists()
        # A cached copy is authenticated again, even if its directory is hash-named.
        cached = home / ".cache" / "tenet" / "verifiers" / digest / "bendtt"
        assert Path(run("verifier", "--install").stdout.strip()) == cached
        assert cached.stat().st_mode & 0o100 and override.stat().st_mode & 0o111 == 0
        assert cached.read_bytes() == content
        del env["TENET_BENDTT"]
        assert Path(run("verifier", "--install").stdout.strip()) == cached
        assert run("prove", "--verdict", proof).stderr.count(receipt) == 1
        cached.write_bytes(content + b"changed")
        assert "SHA-256 mismatch" in run("build", "--release", proof, "-o", artifact, ok=False).stderr
        assert artifact.read_bytes() == old
        assert cached.read_bytes() == content + b"changed"
    print(f"{machine} {platform.system()}: offline pinned override, cache, release and corruption passed")


if __name__ == "__main__":
    main()
