#!/usr/bin/env python3
"""Check Pair share updates at fee recipients, the contract, zero and stored addresses."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

TOOLS = Path(__file__).resolve().parent
lp = runpy.run_path(str(TOOLS / "check-pair-lp-refinement.py"))
Code = runpy.run_path(str(TOOLS / "check-send-refinement.py"))["Code"]
PAIR, OWNER = lp["PAIR"], lp["USER"]
FACTORY, TOKEN, FEE = (n.to_bytes(20, "big") for n in (901, 905, 907))
WORD = lp["word"]
MAX = 2**256 - 1
WRAPPERS = """  entry issueFee(n: U256):
    do Tx<LiquidityPair,Unit>:
      recipient: Address <- Tx.ask(Factory.feeTo(),self.source)
      self.issue(recipient,n)

  entry seed():
    do Tx<LiquidityPair,Unit>:
      self.issue(Address.zero(),1000)

  entry burnHere(n: U256):
    do Tx<LiquidityPair,Unit>:
      self.destroy(Tx.address(),n)

  entry issueToken(n: U256):
    do Tx<LiquidityPair,Unit>:
      self.issue(self.asset0,n)

  view fees() -> U256: self.shares[self.source]

  entry mintEither(+mode: U256, +who: Address, +amount: U256):
    do Tx<LiquidityPair,Unit>:
      recipient: Address <- Tx.ask(Factory.feeTo(),self.source)
      if mode != 0:
        self.issue(recipient,amount)
      else:
        self.issue(who,amount)
        self.issue(Address.zero(),amount)
"""
SOL = """pragma solidity =0.5.16;
import './UniswapV2ERC20.sol';
interface Factory { function feeTo() external view returns (address); }
contract Subject is UniswapV2ERC20 {
  address factory;
  address token;
  function issueFee(uint n) external { _mint(Factory(factory).feeTo(), n); }
  function seed() external { _mint(address(0), 1000); }
  function burnHere(uint n) external { _burn(address(this), n); }
  function issueToken(uint n) external { _mint(token, n); }
  function mintEither(uint mode,address who,uint n) external {
    address recipient = Factory(factory).feeTo();
    if(mode != 0) _mint(recipient,n);
    else { _mint(who,n); _mint(address(0),n); }
  }
  function fees() external view returns(uint) { return balanceOf[factory]; }
}"""


def source(raw):
    return (
        raw[: raw.index("def quotient")]
        + raw[
            raw.index("@abi(solidity_v1)\ncontract LiquidityPair:") : raw.index(
                "  view name()"
            )
        ]
        + raw[raw.index("  action issue(") : raw.index("  action move(")]
        + WRAPPERS
    )


def reference(solc, root, work):
    hashes = {
        "UniswapV2ERC20.sol": "b8ce88929ce2c93b8fce385f8d57701b1a64c600a95317ea5f3561d36297be32",
        "interfaces/IUniswapV2ERC20.sol": "7948069aea398dec4b7e771ffc749a24fdce3a64673a1b14deae960e7a54c603",
        "libraries/SafeMath.sol": "4b1c95ff75de7342e0fadff58064820a4eb7c2fcb422a75b4994980ce8e216ae",
    }
    sources = {"Subject.sol": {"content": SOL}}
    for name, expected in hashes.items():
        content = (root / name).read_bytes()
        assert hashlib.sha256(content).hexdigest() == expected
        sources[name] = {"content": content.decode()}
    request = {
        "language": "Solidity",
        "sources": sources,
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "outputSelection": {"*": {"*": ["evm.deployedBytecode.object"]}},
        },
    }
    with (work / "solc.json").open("wb") as f:
        subprocess.run(
            [solc, "--standard-json"],
            input=json.dumps(request).encode(),
            stdout=f,
            check=True,
        )
    compiled = json.loads((work / "solc.json").read_bytes())
    return bytes.fromhex(
        compiled["contracts"]["Subject.sol"]["Subject"]["evm"]["deployedBytecode"][
            "object"
        ]
    )


def execute(runtime, scenario, tenet, static):
    method, args, supply, shares, field, reply, ok = scenario
    state = lp["state"]()
    status = Code()
    status.emit(("CODECOPY", 0, ("address", "data"), len(reply)))
    status.emit(("RETURN" if ok else "REVERT", 0, len(reply)))
    status.label("data", False)
    status.raw.extend(reply)
    state.set_code(FACTORY, status.image())
    state.set_storage(PAIR, 0, supply)
    for i, addr in enumerate((FACTORY, field), 3 if tenet else 5):
        state.set_storage(PAIR, i, (0xAC << 160) | int.from_bytes(addr, "big"))
    keys = (bytes(20), PAIR, OWNER, FACTORY, TOKEN, FEE)
    slots = [int.from_bytes(keccak(bytes(12) + who + WORD(1)), "big") for who in keys]
    for slot, val in zip(slots, shares):
        state.set_storage(PAIR, slot, val)
    raw = keccak(method.encode())[:4] + b"".join(map(WORD, args))
    out = state.computation_class.apply_message(
        state,
        Message(5_000_000, PAIR, OWNER, 0, raw, runtime, is_static=static),
        BaseTransactionContext(0, OWNER),
    )
    return (
        out.is_error,
        bytes(out.output),
        out.get_log_entries(),
        tuple(state.get_storage(PAIR, i) for i in [0, *slots]),
        tuple(
            (c.msg.to, c.msg.is_static, bytes(c.msg.data), c.is_error, bytes(c.output))
            for c in out.children
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("tenet", "frontend", "source", "solc", "upstream"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    tool, frontend = args.tenet.resolve(), args.frontend.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        src, book, image = (
            work / n for n in ("subject.tenet", "subject.bendtt", "subject.json")
        )
        src.write_text(source(args.source.read_text()))
        subprocess.run(
            [frontend, "prove", "--verdict", src, "-o", book],
            cwd=frontend.parents[3],
            check=True,
        )
        official = subprocess.check_output(
            [tool, "verifier", "--install"], text=True
        ).strip()
        subprocess.run([tool, "kernel", book], check=True)
        subprocess.run([official, book], check=True)
        subprocess.run([tool, "lower-book", book, "-o", image], check=True)
        creation, runtime = (
            bytes.fromhex(json.loads(image.read_bytes())[k][2:])
            for k in ("bytecode", "deployedBytecode")
        )
        lp["verify"](tool, book, work, creation, runtime, True)
        oracle = reference(args.solc.resolve(), args.upstream, work)
        shares = (1, 7, 3, 23, 5, 47)
        cases = []

        def add(
            method,
            args=(),
            supply=15,
            values=shares,
            field=TOKEN,
            reply=bytes(12) + FEE,
            good=True,
        ):
            cases.append((method, args, supply, values, field, reply, good))

        for address in (FEE, bytes(20), PAIR, OWNER, FACTORY, TOKEN):
            add("issueFee(uint256)", (9,), reply=bytes(12) + address)
        add("issueFee(uint256)", (9,), reply=b"\xff" * 12 + FEE + b"tail")
        add("issueFee(uint256)", (0,), reply=bytes(31))
        add("issueFee(uint256)", (1,), reply=b"foreign revert", good=False)
        add("issueFee(uint256)", (1,), supply=MAX)
        add("issueFee(uint256)", (1,), values=(*shares[:-1], MAX))
        add("burnHere(uint256)", (6,))
        add("burnHere(uint256)", (8,))
        add("burnHere(uint256)", (6,), supply=2)
        add("seed()")
        add("fees()")
        for token in (PAIR, OWNER, bytes(20), TOKEN):
            add("issueToken(uint256)", (3,), field=token)
        for mode in (0, 1):
            for who in (bytes(20), OWNER, FEE):
                add(
                    "mintEither(uint256,address,uint256)",
                    (mode, int.from_bytes(who, "big"), 5),
                )
        for case in cases:
            for static in (False, True):
                actual = execute(runtime, case, True, static)
                expected = execute(oracle, case, False, static)
                assert actual == expected, (case, static, actual, expected)
        # A different address provenance still produces well-formed EVM code.
        # Change the contract-address input to the caller and compare outcomes.
        i = 0
        changed = 0
        while i < len(runtime):
            op = runtime[i]
            if op == 0x30:
                mutation = runtime[:i] + b"\x33" + runtime[i + 1 :]
                if execute(mutation, cases[11], True, False) != execute(
                    oracle, cases[11], False, False
                ):
                    lp["verify"](
                        tool,
                        book,
                        work,
                        creation[: -len(runtime)] + mutation,
                        mutation,
                        False,
                    )
                    changed += 1
            i += 1 + max(0, min(32, op - 0x5F)) if 0x60 <= op <= 0x7F else 1
        assert changed
    print(
        f"{len(cases)*2} checked-key executions matched the original Uniswap mint and burn operations."
    )


if __name__ == "__main__":
    main()
