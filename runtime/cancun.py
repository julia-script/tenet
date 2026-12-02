"""Tenet's adapter to the pinned Ethereum execution specification."""
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def replay(path):
    from ethereum_spec_tools.evm_tools.statetest import read_test_cases, run_test_case
    from ethereum_spec_tools.evm_tools.t8n import ForkCache

    results = []
    with ForkCache() as forks:
        for case in read_test_cases(path):
            if case.fork_name != "Cancun":
                continue
            result = run_test_case(case, forks)
            state = "0x" + result.state_root.hex()
            logs = "0x" + result.logs_hash.hex()
            passed = (state == case.post["hash"] and logs == case.post["logs"]
                      and bool(result.rejected) == bool(case.post.get("expectException")))
            results.append(dict(name=case.key, index=case.index, stateRoot=state, logsHash=logs,
                                gasUsed=int(result.gas_used), passed=passed))
    if not results:
        raise ValueError("fixture contains no Cancun post-states")
    print(json.dumps(results))
    return 0 if all(case["passed"] for case in results) else 1


def execute(path):
    from tempfile import TemporaryDirectory
    from ethereum_spec_tools.evm_tools import main as run_evm

    with open(path) as source, TemporaryDirectory(prefix="tenet-transition-") as scratch:
        block = json.load(source)
        if not isinstance(block, dict) or not {"alloc", "env", "txs"}.issubset(block):
            raise ValueError("expected alloc, env and txs in the transition file")
        chain_id = block.get("chainId", 1)
        if isinstance(chain_id, str):
            chain_id = int(chain_id, 0)
        if type(chain_id) is not int or not 0 <= chain_id < 2**64:
            raise ValueError("chainId must be an unsigned 64-bit integer")
        source.seek(0)
        return run_evm(["t8n", "--state.fork", "Cancun", "--state.chainid", str(chain_id),
                        "--input.alloc", "stdin", "--input.env", "stdin", "--input.txs", "stdin",
                        "--output.alloc", "stdout", "--output.result", "stdout", "--output.body", "stdout",
                        "--output.basedir", scratch], in_file=source)


def precompile(path):
    import resource
    from types import SimpleNamespace

    from ethereum.forks.cancun.vm.exceptions import ExceptionalHalt
    from ethereum.forks.cancun.vm.precompiled_contracts.mapping import PRE_COMPILED_CONTRACTS
    from ethereum_types.numeric import Uint

    # The Silk simulator abstracts available gas. Bound host work separately
    # when a caller forwards that abstract maximum to a costly precompile.
    for category, ceiling in [(resource.RLIMIT_CPU, 15), (resource.RLIMIT_AS, 768 << 20)]:
        soft, hard = resource.getrlimit(category)
        limits = [n for n in (soft, hard, ceiling) if n != resource.RLIM_INFINITY]
        resource.setrlimit(category, (min(limits), hard))
    raw = Path(path).read_bytes()
    target = raw[:1].rjust(20, b"\0")
    gas = Uint(int.from_bytes(raw[1:33], "big") + int.from_bytes(raw[33:35], "big"))
    frame = SimpleNamespace(message=SimpleNamespace(data=raw[35:]), gas_left=gas, output=b"")
    try:
        PRE_COMPILED_CONTRACTS[target](frame)
    except ExceptionalHalt:
        return 3
    except (MemoryError, OverflowError):
        return 4
    sys.stdout.buffer.write((int(gas) - int(frame.gas_left)).to_bytes(32, "big"))
    sys.stdout.buffer.write(frame.output)
    return 0


def main():
    try:
        installed = version("ethereum-execution")
    except PackageNotFoundError:
        installed = None
    if installed != "2.20.0":
        print("Tenet needs ethereum-execution==2.20.0 in its Python environment", file=sys.stderr)
        return 2
    if sys.argv[1] == "precompile":
        return precompile(sys.argv[2])
    try:
        return execute(sys.argv[2]) if sys.argv[1] == "execute" else replay(sys.argv[2])
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Invalid Cancun input: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
