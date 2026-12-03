"""Check the canonical default for typed queries against Cancun STATICCALLs."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

HERE = Path(__file__).resolve().parent
anchors = runpy.run_path(str(HERE / "check-uniform-anchors.py"))
data, apps, word = (anchors[k] for k in ("data", "applications", "word"))
caller, account, token = (v.to_bytes(20, "big") for v in (0x200, 0x425, 0xada))
SOLIDITY = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
interface Asset { function balanceOf(address) external view returns (uint256); }
interface Factory { function feeTo() external view returns (address); }
contract Queries {
  Asset asset0;
  Factory source;
  function probe() external view returns (uint256) { return asset0.balanceOf(address(this)); }
  function fee() external view returns (address) { return source.feeTo(); }
}
"""


def runtime(compiler, work, source=SOLIDITY, contract="Queries"):
    query = {"language": "Solidity", "sources": {"Queries.sol": {"content": source}},
             "settings": {"evmVersion": "cancun", "outputSelection": {"*": {contract: ["evm.deployedBytecode.object"]}}}}
    with (work / "solc.json").open("w+") as out:
        subprocess.run([compiler, "--standard-json"], input=json.dumps(query), text=True, stdout=out, check=True)
        out.seek(0)
        parsed = out.read()
    result = json.loads(parsed[parsed.index("{"):])
    return bytes.fromhex(result["contracts"]["Queries.sol"][contract]["evm"]["deployedBytecode"]["object"])


def execute(code, signature, payload, refused):
    context = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    state.set_code(account, code)
    for slot in (0, 1):
        state.set_storage(account, slot, int.from_bytes(token, "big"))
    size = len(payload)
    # The independent foreign contract returns or reverts with exactly payload.
    reply = bytes((0x60, size, 0x60, 10, 0x5f, 0x39, 0x60, size, 0x5f, 0xfd if refused else 0xf3))
    state.set_code(token, reply + payload)
    msg = Message(1_000_000, account, caller, 0, keccak(signature.encode())[:4], code)
    out = state.computation_class.apply_message(state, msg, BaseTransactionContext(0, caller))
    child, = out.children
    assert child.msg.is_static and child.msg.to == token and child.output == payload
    return msg.data, bytes(child.msg.data), out.is_error, out.output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tenet", "source", "solc"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    tenet = args.tenet.resolve()
    original = args.source.read_text()
    interfaces = original[original.index("interface Asset:"):original.index("event Transfer{")]
    # This gate exercises canonical replies. The versioned Pair interfaces have their own original-bytecode gate.
    interfaces = interfaces.replace("@abi(solidity_v1)\n", "")
    balance = next(line.strip() for line in original.splitlines() if "b0: U256 <- Tx.ask(Asset.balanceOf(Tx.address())" in line)
    fee = next(line.strip() for line in original.splitlines() if "recipient: Address <- Tx.ask(Factory.feeTo()" in line)
    src = ("import Base\n" + interfaces + "contract Queries:\n  state:\n    asset0: Address\n    source: Address\n"
           f"  entry probe() -> U256:\n    do Tx<Queries,U256>:\n      {balance}\n      return b0\n"
           f"  entry fee() -> Address:\n    do Tx<Queries,Address>:\n      {fee}\n      return recipient\n")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        subject, checked, book = (work / f for f in ("queries.tenet", "observer.tenet", "queries.bendtt"))
        subject.write_text(src)
        env = dict(os.environ, PATH="/nonexistent")
        env.pop("TENET_BEND", None)
        subprocess.run([tenet, "prove", "--check-only", subject], check=True, env=env)
        anchors["export_observer"](tenet, subject, checked, book)
        code = runtime(args.solc.resolve(), work)
        pool = anchors["BytePool"]()
        addr = lambda x: word(int.from_bytes(x, "big"),160)
        zero = word(0,256)
        start = data("Queries", addr(token), addr(token))
        changed = data("Queries", addr(caller), addr(account))
        environment = data("chain_3a_Env", addr(caller), zero, zero, word(1,256), addr(account), word(1,256), data("False"))
        fuel = data("Zero")
        for _ in range(4):
            fuel = data("Succ", fuel)
        cases = [("probe()", (7).to_bytes(32), False), ("probe()", b"", False), ("probe()", b"bad", True),
                 ("fee()", token.rjust(32,b"\0"), False), ("fee()", b"\xff"*32, False)]
        with book.open("a") as out:
            for i, (method, reply, refused) in enumerate(cases):
                payload, asked, failed, returned = execute(code, method, reply, refused)
                expected = data("AnchorReverted",pool.bytes(returned)) if failed else data("AnchorComplete",start,pool.bytes(returned))
                request = data("AnchorAsked", start, data("trace_3a_Query", addr(token), pool.bytes(asked)))
                receipt = data("AnchorReceipt", expected, anchors["listed"]([request]), data("Nil"))
                answer = data("trace_3a_Bad" if refused else "trace_3a_Good", pool.bytes(reply))
                answers = data("AnchorAnswer", changed, word(100,256), answer, data("AnchorEmpty"))
                tree = apps("observed__entry", start, zero, environment, pool.bytes(payload))
                left = apps("anchor__observe", "-Queries", fuel, tree, answers)
                pool.flush(out)
                out.write(f"QueryCase{i} : {{{left} == {receipt} : (AnchorReceipt -Queries)}} = {{==}}\n")
        subprocess.run([tenet, "kernel", book], check=True)
        official = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
        subprocess.run([official, book], check=True)
        for old, new in [("Asset.balanceOf(Tx.address())","Asset.transfer(Tx.address(),1)"),
                         ("Factory.feeTo()", "Factory.missing()"), ("b0: U256 <-", "b0: Address <-"),
                         ("Asset.balanceOf(Tx.address())", "Asset.balanceOf(True{})")]:
            subject.write_text(src.replace(old,new))
            result = subprocess.run([tenet, "prove", "--check-only", subject], env=env, capture_output=True)
            assert result.returncode, new
    print("Both kernels checked five independent Cancun STATICCALL receipts. Silk rejected four invalid queries.")


if __name__ == "__main__":
    main()
