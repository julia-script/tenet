#!/usr/bin/env python3
"""Compare the original Journal's ordered receipt logs with frozen Cancun observations."""
import argparse
import json
from pathlib import Path
import runpy
import sys
import tempfile

from refinement_anchors import read, replay

scalar = runpy.run_path(str(Path(__file__).with_name("check-scalar-refinement.py")))
process = runpy.run_path(str(Path(__file__).with_name("check-register-refinement.py")))["process"]


# The independent cohort also deploys solc 0.8.30's equivalent Journal.
SOLIDITY = ("328071feff5dfd63911bbc75be5af5ecf78bce362bc50524e44f0f6ad8409e81",
            "6f9bccc3daaba9c2b9510eff7f136159930df977ac38896cb0d31921c81e77b5")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "book", "caller-book", "anchors"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    anchors = args.anchors.resolve()
    sys.path.insert(0, str(anchors.parents[1]))
    inputs = [read("event-history", path / "event-history.json.gz")
              for path in (anchors, anchors / "generated")]
    tool = args.tenet.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)

        def image(book):
            target = directory / "image.json"
            process(tool, ["lower-book", book, "-o", target], True)
            data = json.loads(target.read_bytes())
            return tuple(bytes.fromhex(data[field].removeprefix("0x"))
                         for field in ("bytecode", "deployedBytecode"))

        book = args.book.resolve()
        creation, runtime = image(book)
        scalar["verify"](tool, book, directory, creation, runtime, True)
        def differences(cohort, creation, runtime):
            other = [SOLIDITY] if SOLIDITY[0] in cohort["blobs"] else []
            return replay("event-history", cohort, creation, runtime, other)

        for cohort in inputs:
            assert not differences(cohort, creation, runtime)
        assert creation.endswith(runtime)
        prefix = creation[:-len(runtime)]
        # A reduced topic count changes an externally recorded event, even when
        # a later STOP tolerates the unused topic remaining on the stack.
        observed = 0
        for pc, op, _ in scalar["instructions"](runtime):
            if 0xa1 <= op <= 0xa4:
                mutant = runtime[:pc] + bytes([op - 1]) + runtime[pc + 1:]
                assert any(differences(cohort, prefix + mutant, mutant)
                           for cohort in inputs)
                scalar["verify"](tool, book, directory, prefix + mutant, mutant, False)
                observed += 1
        assert observed == 4, observed
        caller = args.caller_book.resolve()
        c, r = image(caller)
        scalar["verify"](tool, caller, directory, c, r, True)
        pcs = [pc for pc, op, _ in scalar["instructions"](r) if op == 0x33]
        assert pcs and c.endswith(r)
        for pc in pcs:
            changed = r[:pc] + bytes([0x34]) + r[pc + 1:]
            scalar["verify"](tool, caller, directory, c[:-len(r)] + changed, changed, False)
        print(f"Journal: {sum(len(x['cases']) for x in inputs)} frozen Cancun roots, "
              f"{observed} changed logs; caller-indexed source replayed symbolically")


if __name__ == "__main__":
    main()
