"""Compare Pair swaps and flash callbacks with the unmodified published Cancun runtime."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch

from eth_abi import encode
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak
from burn import mapping_slot
from mint import H, ROOT
from sync import response
from token_stub import selector, token

FLASH = """pragma solidity =0.5.16;
interface Asset { function transfer(address to,uint value) external returns(bool); }
contract Recipient {
  function uniswapV2Call(address,uint,uint,bytes calldata data) external {
    (address asset,uint amount,bool probe) = abi.decode(data,(address,uint,bool));
    if (probe) {
      (bool ok,bytes memory err)=msg.sender.call(abi.encodeWithSignature("sync()"));
      require(!ok && keccak256(err)==keccak256(abi.encodeWithSignature("Error(string)","UniswapV2: LOCKED")));
    }
    require(Asset(asset).transfer(msg.sender,amount));
  }
}"""


def flash(compiler, path):
    req = {
        "language": "Solidity",
        "sources": {"Recipient.sol": {"content": FLASH}},
        "settings": {"outputSelection": {"*": {"Recipient": ["evm.deployedBytecode.object"]}}},
    }
    with path.open("w+") as f:
        subprocess.run([compiler, "--standard-json"], input=json.dumps(req), text=True, stdout=f, check=True)
        f.seek(0)
        compiled = json.load(f)
    return bytes.fromhex(
        compiled["contracts"]["Recipient.sol"]["Recipient"]["evm"]["deployedBytecode"]["object"]
    )


def dynamic_fields(tool, work):
    subject = work / "fields.tenet"
    subject.write_text(
        """import Base
interface Receiver:
  entry two(first: Bytes,number: U256,second: Bytes)
contract Mixed:
  state:
    value: U256
  entry forward(first: Bytes,number: U256,second: Bytes):
    do Tx<Mixed,Unit>:
      Tx.call(Receiver.two(first,number,second),Tx.caller(),0)
"""
    )
    book = work / "fields.bendtt"
    H["export_observer"](tool, subject, work / "observed-fields.tenet", book)
    empty = hashlib.sha256(b"{}").hexdigest()
    corpus = {"states": {empty: {}}, "blobs": {}}

    def blob(data):
        key = hashlib.sha256(data).hexdigest()
        corpus["blobs"][key] = data.hex()
        return key

    caller = "00" * 19 + "11"
    addr = "00" * 19 + "22"
    pool = H["BytePool"]()
    with book.open("a") as f:
        for i, (first, second) in enumerate([(b"", b""), (bytes(range(33)), b"x"), (b"a" * 31, b"b" * 32)]):
            payload = encode(["bytes", "uint256", "bytes"], [first, 97, second])
            parent = {
                "kind": "call",
                "sender": caller,
                "address": addr,
                "status": "success",
                "logs": [],
                "static": False,
                "before": empty,
                "after": empty,
                "at_entry": empty,
                "output": blob(b""),
                "data": blob(selector("forward(bytes,uint256,bytes)") + payload),
                "environment": {"block": 1, "timestamp": 0, "chain": 1},
            }
            child = dict(
                parent,
                sender=addr,
                address=caller,
                children=[],
                data=blob(selector("two(bytes,uint256,bytes)") + payload),
            )
            parent["children"] = [child]
            statement = H["proposition"](corpus, i, parent, "Mixed", 1, {}, {}, pool)
            pool.flush(f)
            f.write(statement)
    subprocess.run([tool, "kernel", book], check=True)


def replay(args, work):
    sys.path.insert(0, str(args.anchor_tools.resolve()))
    from anchor_observations import Corpus, restore

    with gzip.open(ROOT / "uniswap-lp.json.gz") as f:
        lp = json.load(f)
    with gzip.open(ROOT / "uniswap-skim.json.gz") as f:
        skim = json.load(f)
    root = lp["cases"][0]
    pair = bytes.fromhex(root["address"])
    runtime = bytes.fromhex(lp["blobs"][lp["runtime"]])
    image = {"bytecode": "0x" + lp["blobs"][lp["creation"]], "deployedBytecode": "0x" + runtime.hex()}
    assert (
        keccak(bytes.fromhex(lp["blobs"][lp["creation"]])).hex()
        == "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"
    )
    contract = flash(args.solc.resolve(), work / "flash.json")
    caller = (0xCA11).to_bytes(20, "big")
    dst = (0xD357).to_bytes(20, "big")
    cases = [
        # name, outputs, extra prepaid inputs, flash behavior/calldata, expected result and immediate children
        ("first token in", (0, 2000), (10000, 0), "", True, 3),
        ("second token in", (18000, 0), (0, 5000), "", True, 3),
        ("two nonzero outputs", (500, 500), (10000, 1000), "", True, 4),
        ("insufficient output", (0, 0), (0, 0), "", False, 0),
        ("too much output", (0, 50000), (0, 0), "", False, 0),
        ("token destination", (20, 0), (1000, 0), "token", False, 0),
        ("missing input", (0, 100), (0, 0), "", False, 3),
        ("invariant fails", (0, 5000), (1, 0), "", False, 3),
        ("first transfer false", (20, 0), (1000, 0), "false", False, 1),
        ("refused output transfer", (0, 100), (1000, 0), "refuse", False, 1),
        ("flash pays first input", (0, 2000), (0, 0), "flash", True, 4),
        ("flash checks reentrant lock", (0, 2000), (0, 0), "lock probe", True, 4),
        ("flash underpayment", (0, 2000), (0, 0), "short repayment", False, 4),
        ("flash reverts", (0, 2000), (10000, 0), "flash refusal", False, 2),
        ("trailing public calldata", (0, 2000), (10000, 0), "trailing", True, 3),
        ("dirty address high bits", (0, 2000), (10000, 0), "dirty", True, 3),
        ("truncated static calldata", (0, 2000), (10000, 0), "truncated", False, 0),
        ("already locked", (0, 2000), (10000, 0), "locked", False, 0),
        ("static swap", (0, 2000), (10000, 0), "static", False, 0),
        ("unused bounded callback bytes", (0, 2000), (10000, 0), "arbitrary", True, 4),
        ("unused oversized callback bytes", (0, 2000), (10000, 0), "oversized", True, 4),
        ("missing recipient code", (0, 2000), (10000, 0), "eoa", False, 1),
    ]
    out = Corpus("Uniswap v2-core v1.0.1 Pair swap", image)
    corpus = out.data
    total_nested = 0
    for label, outputs, inputs, mode, success, count in cases:
        st = restore(out.vm(), lp, root["before"], root["environment"])
        assets = [st.get_storage(pair, 6 + i).to_bytes(20, "big") for i in range(2)]
        for i, asset in enumerate(assets):
            bal = (200000, 50000)[i] + inputs[i]
            mock = runtime
            if i == 0 and mode == "false":
                mock = token(bal, bytes(32), False)
            if i == 1 and mode == "refuse":
                mock = token(bal, b"refused", True)
            st.set_code(asset, mock)
            st.set_storage(asset, mapping_slot(pair), bal)
        if mode == "locked":
            st.set_storage(pair, 12, 0)
        target = assets[0] if mode == "token" else dst
        raw = b""
        if mode in ("flash", "lock probe", "short repayment"):
            raw = encode(
                ["address", "uint256", "bool"],
                [assets[0], 1 if mode == "short repayment" else 10000, mode == "lock probe"],
            )
            st.set_storage(assets[0], mapping_slot(dst), 10000)
            st.set_code(dst, contract)
        elif mode in ("flash refusal", "eoa", "arbitrary", "oversized"):
            raw = b"flash"
            if mode == "flash refusal":
                st.set_code(dst, response(b"callback rejected", True))
            if mode == "arbitrary":
                st.set_code(dst, response(b"successful void callback bytes", False))
            if mode == "oversized":
                st.set_code(dst, bytes.fromhex("6110015ff3"))
        data = selector("swap(uint256,uint256,address,bytes)") + encode(
            ["uint256", "uint256", "address", "bytes"], [*outputs, target, raw]
        )
        if mode == "trailing":
            data += b"trailing"
        if mode == "dirty":
            data = data[:68] + b"\xff" + data[69:]
        if mode == "truncated":
            data = data[:95]
        msg = Message(10_000_000, pair, caller, 0, data, runtime, is_static=mode == "static")
        checks = []
        original_opcode = st.computation_class.opcodes[0x3B]

        def inspect_code(computation):
            stack = computation._stack.values[-1]
            target_word = stack if isinstance(stack, int) else int.from_bytes(stack, "big")
            address = (target_word % 2**160).to_bytes(20, "big")
            if computation.msg.depth == 0 and address == dst:
                checks.append(
                    dict(
                        address=address.hex(),
                        present=bool(computation.state.get_code(address)),
                        afterChildren=len(out.frames[-1]["children"]),
                    )
                )
            original_opcode(computation=computation)

        with patch.dict(st.computation_class.opcodes, {0x3B: inspect_code}):
            result = st.computation_class.apply_message(st, msg, BaseTransactionContext(0, caller))
        assert checks == ([dict(address=dst.hex(), present=mode != "eoa", afterChildren=1)] if raw else []), (
            label,
            checks,
        )
        corpus["cases"][-1]["codeObservations"] = checks
        assert result.is_error != success and len(result.children) == count, (label, len(result.children))
        for child, frame in zip(result.children, corpus["cases"][-1]["children"], strict=True):
            assert child.msg.sender == pair and child.msg.value == 0
            if child.msg.is_static:
                assert not child.msg.should_transfer_value
                frame["kind"] = "staticcall"
            else:
                assert child.msg.should_transfer_value
            if child.msg.to == dst:
                expected = selector("uniswapV2Call(address,uint256,uint256,bytes)") + encode(
                    ["address", "uint256", "uint256", "bytes"], [caller, *outputs, raw]
                )
                assert child.msg.data == expected
                total_nested += len(child.children)
                if mode == "lock probe":
                    assert (
                        len(child.children) == 2
                        and child.children[0].msg.to == pair
                        and child.children[0].is_error
                    )
                    assert child.children[1].msg.to == assets[0] and not child.children[1].is_error
                if mode == "flash":
                    assert len(child.children) == 1 and child.children[0].msg.to == assets[0]
        if mode == "eoa":
            assert (
                not st.get_code(dst)
                and not result.output
                and all(child.msg.to != dst for child in result.children)
            )
        if success and mode in ("flash", "lock probe"):
            assert (
                st.get_storage(assets[0], mapping_slot(pair)) == 210000
                and st.get_storage(assets[0], mapping_slot(dst)) == 0
            )
        if mode == "short repayment":
            assert st.get_storage(assets[0], mapping_slot(dst)) == 10000
    corpus.update(projectedScalars=lp["projectedScalars"], mappingPreimages=skim["mappingPreimages"])
    source, book = work / "pair.tenet", work / "pair.bendtt"
    original = args.source.read_text()
    source.write_text(original)
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    pool = H["BytePool"]()
    mapping = {1: 1, 2: 2}
    paths = H["mapping_paths"](corpus, mapping)

    def claim(i, case, pool):
        return H["proposition"](
            corpus,
            i,
            case,
            "LiquidityPair",
            13,
            mapping,
            paths,
            pool,
            False,
            {3: int(lp["domainSeparator"], 0)},
        )

    def compare_only(idx, observation, accepted, definitions):
        book.write_bytes(definitions)
        pool = H["BytePool"]()
        with book.open("a") as f:
            text = claim(idx, observation, pool)
            pool.flush(f)
            f.write(text)
        result = subprocess.run([args.tenet.resolve(), "kernel", book], text=True, capture_output=True)
        if accepted:
            assert result.returncode == 0, result.stderr
        else:
            assert result.returncode == 1 and f"rejected Anchor{idx}" in result.stderr, result.stderr

    definitions = book.read_bytes()
    oversized = next(i for i, c in enumerate(cases) if c[3] == "oversized")
    with book.open("a") as f:
        for i, case in enumerate(corpus["cases"]):
            if i == oversized:
                continue
            text = claim(i, case, pool)
            pool.flush(f)
            f.write(text)
    subprocess.run([args.tenet.resolve(), "kernel", book], check=True)
    # The real callback returns 4097 bytes. The independently required source
    # reply bound refuses that result even though Solidity ignores it.
    compare_only(oversized, corpus["cases"][oversized], False, definitions)
    eoa = len(cases) - 1
    present = dict(corpus["cases"][eoa])
    present["codeObservations"] = [dict(corpus["cases"][eoa]["codeObservations"][0], present=True)]
    compare_only(eoa, present, False, definitions)
    guard = "        present: Bool <- Tx.has_code(to)\n        Tx.require(present,Bytes.empty())\n"
    assert original.count(guard) == 1
    source.write_text(original.replace(guard, ""))
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    erased = dict(corpus["cases"][eoa], codeObservations=[])
    compare_only(eoa, erased, False, book.read_bytes())
    callee = "@abi(solidity_v1)\ninterface Callee:"
    assert original.count(callee) == 1
    source.write_text(original.replace(callee, "interface Callee:"))
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    arbitrary = next(i for i, c in enumerate(cases) if c[3] == "arbitrary")
    compare_only(arbitrary, corpus["cases"][arbitrary], False, book.read_bytes())
    # Each of these calls succeeds under the published decoder and fails under
    # the canonical decoder. Keep both concrete ABI policy distinctions.
    attr = "@abi(solidity_v1)\ncontract LiquidityPair:"
    assert original.count(attr) == 1
    source.write_text(original.replace(attr, "contract LiquidityPair:"))
    H["export_observer"](args.tenet.resolve(), source, work / "observed.tenet", book)
    canonical = book.read_bytes()
    for idx in [i for i, c in enumerate(cases) if c[3] in ("trailing", "dirty")]:
        pool = H["BytePool"]()
        book.write_bytes(canonical)
        with book.open("a") as f:
            text = claim(idx, corpus["cases"][idx], pool)
            pool.flush(f)
            f.write(text)
        rejected = subprocess.run([args.tenet.resolve(), "kernel", book], text=True, capture_output=True)
        assert rejected.returncode == 1 and f"rejected Anchor{idx}" in rejected.stderr
    start, end = original.index("  entry swap("), original.index("  entry skim(")
    marks = list(re.finditer(r"\+(?=[a-z])", original[start:end]))
    assert len(marks) == 10
    for mark in marks:
        pos = start + mark.start()
        source.write_text(original[:pos] + original[pos + 1 :])
        r = subprocess.run(
            [args.tenet.resolve(), "prove", "--check-only", source], text=True, capture_output=True
        )
        assert r.returncode == 1 and re.search(r"live check rejected (?:action\.swap|continuation\.swap\.s\d+)(?:\s|$)", r.stderr), r.stderr
    dynamic_fields(args.tenet.resolve(), work)
    print(
        f"Both kernels checked {len(cases)-1} full published swaps and {total_nested} nested callback calls. The empty-code and nonempty void-reply cases agreed. The separate 4097-byte reply disagreed. All ten marker reversions failed."
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("tenet", "source", "anchor-tools", "solc"):
        p.add_argument("--" + key, type=Path, required=True)
    with tempfile.TemporaryDirectory() as directory:
        replay(p.parse_args(), Path(directory))
