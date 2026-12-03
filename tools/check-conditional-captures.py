"""Check exclusive ownership of live values and dependent evidence across Bool arms."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    offline = os.environ.copy()
    offline.pop("TENET_BEND", None)
    offline["PATH"] = "/nonexistent"
    calls = ROOT / "examples/conditional-calls/router.tenet"
    writes = ROOT / "examples/conditional-writes/router.tenet"
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for original in (calls, writes):
            subprocess.run([tenet, "prove", "--check-only", original], check=True, env=offline)
            subprocess.run([tenet, "prove", "--verdict", original, "-o", folder / (original.parent.name + ".bendtt")], check=True)
        line = "          self.current := U256.sub(b,a,witness)"
        source = calls.read_text()
        if source.count(line) != 1:
            raise ValueError("expected a single witnessed subtraction in the selected true arm")
        for label, checker, changed in [
            ("twice", "live", source.replace(line, line + "\n" + line)),
            ("wrong-bound", "type", source.replace(line, "          self.current := U256.sub(a,b,witness)")),
        ]:
            project = folder / (label + ".tenet")
            project.write_text(changed)
            result = subprocess.run([tenet, "prove", "--check-only", project], env=offline, capture_output=True, text=True)
            if result.returncode != 1 or f"native {checker} check rejected action.once" not in result.stderr:
                raise ValueError(f"{label} failed to reject the changed witnessed branch: {result.stderr}")
    print("Both original conditional contracts check; doubled evidence and swapped bound operands reject.")


if __name__ == "__main__":
    main()
