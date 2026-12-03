#!/usr/bin/env python3
"""Exercise Tenet's user commands and the resulting contract on an independent EVM."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote

from eth.constants import BLANK_ROOT_HASH
from eth.db.atomic import AtomicDB
from eth.vm.execution_context import ExecutionContext
from eth.vm.forks.cancun import CancunVM
from eth.vm.message import Message
from eth.vm.transaction_context import BaseTransactionContext
from eth_hash.auto import keccak

ROOT = Path(__file__).resolve().parents[1]


def deploy_cancun(artifact, constructor_data=b"", value=0, *, reject_trailing=True):
    context = ExecutionContext(bytes(20), 0, 1, 0, bytes(32), 30_000_000, [], 1, 0, 0)
    state = CancunVM.get_state_class()(AtomicDB(), context, BLANK_ROOT_HASH)
    account = (0x1234).to_bytes(20, "big")
    sender = (0xabcd).to_bytes(20, "big")
    tx = BaseTransactionContext(0, sender)
    vm = state.computation_class
    init = bytes.fromhex(artifact["bytecode"][2:])
    runtime = bytes.fromhex(artifact["deployedBytecode"][2:])
    if value:
        state.set_balance(sender, value)
    init += constructor_data
    assert not vm.apply_create_message(state, Message(5_000_000, b"", sender, value, b"", init,
                                                       create_address=account), tx).is_error
    assert state.get_code(account) == runtime
    bad_init = Message(5_000_000, b"", sender, 0, b"", init + b"\0", create_address=(1235).to_bytes(20, "big"))
    if reject_trailing:
        assert vm.apply_create_message(state, bad_init, tx).is_error
    return state, account, sender, tx, vm, runtime


def run_cancun(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    for signature, args, value in [
        ("double(uint256)", [1 << 255], 0),
        ("difference(uint256,uint256)", [3, 7], 2**256 - 4),
    ]:
        data = keccak(signature.encode())[:4] + b"".join(n.to_bytes(32, "big") for n in args)
        def frame(payload):
            msg = Message(500_000, account, sender, 0, payload, runtime, is_static=True)
            return vm.apply_message(state, msg, tx)
        result = frame(data)
        assert not result.is_error and result.output == value.to_bytes(32, "big")
        assert not result.get_log_entries() and frame(data[:-1]).is_error and frame(data + b"\0").is_error


def check_precompile_views(artifact):
    from eth_abi import encode

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    inputs = [b"abc"] + [bytes((i * 17 + 3) % 256 for i in range(length))
                          for length in [0, 1, 31, 32, 33, 55, 56, 63, 64, 65, 128, 193]]
    for data in inputs:
        words = (len(data) + 31) // 32
        digest = hashlib.sha256(data).digest()
        ripemd = bytes(12) + hashlib.new("ripemd160", data).digest()
        for selector, params, target, raw, expected, cost in [
            (b"echo(bytes,bytes)", encode(["bytes", "bytes"], [b"skip this argument", data]),
             4, data, encode(["bytes"], [data]), 15 + 3 * words),
            (b"digest(bytes)", encode(["bytes"], [data]), 2, digest, digest, 60 + 12 * words),
            (b"ripemd(bytes)", encode(["bytes"], [data]), 3, ripemd, ripemd, 600 + 120 * words),
        ]:
            payload = keccak(selector)[:4] + params
            result = vm.apply_message(state, Message(500_000, account, sender, 0, payload, runtime, is_static=True), tx)
            assert not result.is_error and result.output == expected
            child, = result.children
            assert int.from_bytes(child.msg.code_address, "big") == target
            assert child.msg.is_static and child.msg.data_as_bytes == data and child.output == raw
            assert child.get_gas_used() == cost
            malformed = Message(500_000, account, sender, 0, payload[:-1], runtime, is_static=True)
            rejected = vm.apply_message(state, malformed, tx)
            assert rejected.is_error and not rejected.children

    for size in (4096, 4097):
        data = bytes([0x5a]) * size
        payload = keccak(b"echo(bytes,bytes)")[:4] + encode(["bytes", "bytes"], [b"",data])
        result = vm.apply_message(state, Message(1_000_000,account,sender,0,payload,runtime,is_static=True),tx)
        child, = result.children
        assert not child.is_error and child.output == data
        assert result.is_error == (size > 4096)
        assert result.output == (b"" if size > 4096 else encode(["bytes"],[data]))
        payload = keccak(b"digest(bytes)")[:4] + encode(["bytes"], [data])
        digest = vm.apply_message(state, Message(1_000_000,account,sender,0,payload,runtime,is_static=True),tx)
        assert not digest.is_error and digest.output == hashlib.sha256(data).digest()


def check_templates(run, project, no_tools):
    proof = ROOT / "examples/templates/PROOF.tenet"
    run("prove", "--check-only", proof, env=no_tools)
    run("build", proof, "-o", "templates.json", env=no_tools)
    artifact = json.loads((project / "templates.json").read_bytes())
    assert artifact["manifest"]["kernels"] == ["silk"]
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    for x in [0, 1, (1 << 255) + 11, (1 << 256) - 1]:
        word = x.to_bytes(32, "big")
        payload = keccak(b"mirror(uint256)")[:4] + word
        result = vm.apply_message(state, Message(500_000, account, sender, 0, payload, runtime, is_static=True), tx)
        assert not result.is_error and result.output == word

    library = ROOT / "tools/fixtures/library-templates.tenet"
    run("prove", "--check-only", library, env=no_tools)
    run("prove", "--verdict", library)
    altered = project / "changed-template-rule.tenet"
    source = library.read_text()
    altered.write_text(source.replace("o: F.Out) -> Type: Unit", "o: F.Out) -> Type: Empty"))
    assert "native type check rejected movement" in run("prove", "--check-only", altered, env=no_tools, success=False)
    altered.write_text(source + "\ndef open_rule(x: C.Entry(Unit)) -> Type: M.MoveRule(Unit,Unit,inv,clear,transition_rule,x)\n")
    run("prove", "--check-only", altered, env=no_tools, success=False)
    altered.write_text("import Base\nimport Tenet.Segments as S\ndef generated() -> Type: S.MoveRule.qvvvvvv\n")
    assert "invalid or unfilled native declaration" in run("prove", "--check-only", altered, env=no_tools, success=False)

    trace_instances = ROOT / "tools/fixtures/trace-instances.tenet"
    run("prove", "--check-only", trace_instances, env=no_tools)
    altered.write_text(trace_instances.read_text().replace("ctorTrue(),ctor,p", "ctorFalse(),ctor,p"))
    assert "native type check rejected" in run("prove", "--check-only", altered, env=no_tools, success=False)

    vault = project / "wrong-trace-evidence"
    shutil.copytree(ROOT / "examples/vault", vault)
    trace = vault / "CLIENT.tenet"
    client = (ROOT / "tools/fixtures/uniform-vault-observers.tenet").read_text()
    trace.write_text(client.replace("L.execution.stretches.pays_its_caller(", "L.execution.stretches.only_you_withdraw("))
    assert "native type check rejected" in run("prove", "--check-only", trace, env=no_tools, success=False)

    families = project / "recursive-families.tenet"
    families.write_text("""import Base
import Tenet.Frame as F
import Tenet.Chain as C
import Tenet.Segments as M
import Tenet.Observations as O
import Tenet.Numbers as N

def entry(s: Unit,b: N.U256,e: C.Env,d: F.Bytes) -> F.Run<Unit>:
  F.Over{s,d}
def law_at(e: C.Env,d: F.Bytes,a: Unit,b: Unit,o: F.Out) -> Type: {a == b : Unit}
def invariant_at(s: Unit,b: N.U256) -> Type: Unit
def projection(s: Unit) -> Unit: s
def valid(sc: C.Script<Unit>,s: Unit,b: N.U256,job: C.Job<Unit>,t: Unit,v: N.U256) -> Data:
  C.Valid(Unit,entry,sc,s,b,job,t,v)
def located(p: O.Point<Unit>,s: Unit,b: N.U256,job: C.Job<Unit>,t: Unit,v: N.U256) -> Type:
  O.Located(Unit,entry,p,s,b,job,t,v)
def at(p: M.Focus<Unit>,s: Unit,b: N.U256,job: C.Job<Unit>,e: C.Env,d: F.Bytes,a: Unit) -> Type:
  M.At(Unit,law_at,entry,p,s,b,job,e,d,a)
def ready(s: Unit,b: N.U256,job: C.Job<Unit>,u: Unit,e: C.Env,d: F.Bytes,a: Unit) -> Type:
  M.Ready(Unit,Unit,invariant_at,projection,law_at,s,b,job,u,e,d,a)
""")
    run("prove","--check-only",families.name,env=no_tools)
    with families.open("a") as out:
        out.write("def impossible(b: N.U256) -> valid(C.EndBatch{},Unit{},b,C.Frame{F.Stop{Nil{}}},Unit{},b): Unit{}\n")
    run("prove","--check-only",families.name,env=no_tools,success=False)

    checker = Path(os.environ["TENET_BEND"]) / "bend2/main.ts"
    path = project / "template-parity.bend"
    recursive = ("def repeat(~v: Bool,n: Nat) -> Bool:\n  match n:\n"
                 "    case 0n: v\n    case 1n+p: repeat(v,p)\n")
    wrappers = "def direct(~f: Bool -> Bool,x: Bool) -> Bool: f(f(x))\n"
    # The generic body must stand for every parameter, including unused ones.
    for body, valid in [
        (recursive + "def law_ok() -> {repeat(True{},2n) == True{} : Bool}: {==}", True),
        (recursive.replace("repeat(v,p)", "repeat(v,1n+p)") + "def bad() -> Bool: repeat(True{},2n)", False),
        (wrappers + "def bad(f: Bool -> Bool,x: Bool) -> Bool: direct(f,x)", False),
        ("def lie(~v: Bool) -> {v == True{} : Bool}: {==}\n"
         "def yes() -> {True{} == True{} : Bool}: lie(True{})", False),
        ("def unused(~v: Bool) -> Nat: False{}", False),
        ("def keep(~a: Nat,~b: Nat) -> Nat: a\ndef bad() -> Nat: keep(1n,False{})", False),
        ("def late(b: Bool,~a: Nat) -> Nat: a", False),
        ("def missing_type(~a) -> Nat: 0n", False),
    ]:
        path.write_text("import Base\n" + body + "\n")
        run("prove", "--check-only", path.name, env=no_tools, success=valid)
        pinned = subprocess.run(["bun", checker, path, "--check-only"], capture_output=True)
        assert (pinned.returncode == 0) == valid, pinned.stderr.decode()


def check_structural_patterns(run, project, no_tools):
    path = project / "structural-patterns.bend"
    checker = Path(os.environ["TENET_BEND"]) / "bend2/main.ts"
    source = """import Base
type Goal is Data:
  Keep{}
  Cover{}
def branch(g: Goal, x: Goal, b: Bool, z: Bool) -> Goal:
  match g b:
    case goal True{}: goal
    case Cover{} True{}: Keep{}
    case Keep{} False{}: x
    case Cover{} False{}: Keep{}
def keep() -> {branch(Keep{},Cover{},True{},False{}) == Keep{} : Goal}: {==}
def cover() -> {branch(Cover{},Keep{},True{},False{}) == Cover{} : Goal}: {==}
def otherwise() -> {branch(Keep{},Cover{},False{},True{}) == Cover{} : Goal}: {==}
def flip(h: Bool & Bool) -> Bool & Bool:
  (x,y) = h
  (y,x)
def swapped() -> {flip((True{},False{})) == (False{},True{}) : Bool & Bool}: {==}
"""
    for text, valid in (
        (source, True),
        (source.replace("case goal True{}: goal", "case Bool True{}: Bool"), True),
        (source + "def first(h: Bool & Bool) -> Bool:\n  (x,_) = h\n  x\n", True),
        (source.replace("case goal True{}: goal", "case goal True{}: Keep{}"), False),
        (source.replace("    case Keep{} False{}: x\n", ""), False),
        (source.replace("case goal True{}: goal", "case _ True{}: _"), False),
        (source.replace("case goal True{}: goal", "case Keep True{}: Keep"), False),
        (source.replace("(x,y) = h", "(_,y) = h").replace("  (y,x)", "  (y,_)"), False),
        (source.replace("  (y,x)", "  (x,y)"), False),
        (source.replace("def flip(h:", "def flip(-h:"), False),
    ):
        path.write_text(text)
        run("prove", "--check-only", path.name, env=no_tools, success=valid)
        pinned = subprocess.run(["bun", checker, path, "--check-only"], capture_output=True)
        assert (pinned.returncode == 0) == valid, pinned.stderr.decode()
    path.write_text(source)
    return path


def check_imported_law_order(run, project, no_tools, verified_env):
    folder = project / "law-order"
    folder.mkdir()
    equality = "{True{} == True{} : Bool}"
    (folder / "LAWS.tenet").write_text(
        f"import Base\nlaw yes:\n  {equality}\nlaw checked:\n  {equality}\n"
    )
    proof = folder / "PROOF.tenet"
    source = (
        "import Base\nimport ./LAWS.tenet as L\n"
        "type Chain is Data:\n  End{}\n  Link{tail: Chain}\n"
        f"def early() -> {equality}: L.yes()\n"
        f"def ignore(-p: {equality}) -> {equality}: {{==}}\n"
        f"def later() -> {equality}: ignore(L.yes())\n"
        "def L.yes(): later()\ndef L.checked(): early()\n"
    )
    proof.write_text(source)
    run("prove", "--check-only", proof, env=no_tools)
    export = folder / "checked.bendtt"
    run("prove", "--verdict", proof, "-o", export, env=verified_env)
    book = export.read_text()
    declarations = [line.split(" : ", 1)[0] for line in book.splitlines() if line and not line.startswith(" ")]
    assert declarations.index("Chain.arms") + 1 == declarations.index("Chain")
    assert declarations.index("later") < declarations.index("module1_3a_yes") < declarations.index("early")
    assert declarations.index("early") < declarations.index("module1_3a_checked")
    for old, new, diagnostic, raw_old, raw_new in [
        ("ignore(L.yes())", "L.yes()", "native live check rejected",
         "(ignore -module1_3a_yes)", "module1_3a_yes"),
        ("def L.yes(): later()", "def L.yes(): False{}", "native type check rejected",
         "\n  later\n", "\n  (.False,())\n"),
    ]:
        proof.write_text(source.replace(old, new))
        assert diagnostic in run("prove", "--check-only", proof, env=no_tools, success=False)
        run("prove", "--verdict", proof, "-o", export, env=verified_env, success=False)
        assert export.read_text() == book
        assert book.count(raw_old) == 1
        mutant = folder / "mutant.bendtt"
        mutant.write_text(book.replace(raw_old, raw_new))
        assert diagnostic in run("kernel", mutant, success=False)
        official = subprocess.run([verified_env["TENET_BENDTT"], mutant], capture_output=True)
        assert official.returncode != 0, official.stdout


def check_frame_context(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    state.set_balance(account, 7)
    state.set_balance(sender, 30)

    def call(signature, value=0, static=False):
        msg = Message(500_000, account, sender, value, keccak(signature.encode())[:4], runtime, is_static=static)
        result = vm.apply_message(state, msg, tx)
        assert not result.is_error
        return int.from_bytes(result.output, "big")

    call("capture()", value=11)
    assert call("last()", static=True) == 18
    assert call("addressOf()", static=True) == int.from_bytes(account, "big")
    assert call("sender()", static=True) == int.from_bytes(sender, "big")
    env = state.execution_context
    assert call("environment()", static=True) == 18 + env.timestamp + env.block_number + env.chain_id

    assert [item for item in artifact["abi"] if item["type"] == "receive"] == [
        {"type": "receive", "stateMutability": "payable"}]

    def raw(payload, payment=0, static=False):
        return vm.apply_message(state, Message(500_000, account, sender, payment, payload, runtime, is_static=static), tx)

    assert not raw(b"", 5).is_error and call("last()", static=True) == 5
    for payload in [b"x", b"xx", b"xxx", keccak(b"receive()")[:4], keccak(b"last()")[:4]]:
        assert raw(payload, 1).is_error and state.get_balance(account) == 23
    assert raw(b"", static=True).is_error and call("last()", static=True) == 5
    assert not raw(b"").is_error and call("last()", static=True) == 0


def check_continuation(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    # The checked post-call record uses both fresh storage and actual returned
    # balance. Both values are evaluated before either post-call store executes.
    ops = [runtime[pc] for pc in instructions(runtime)]
    post = ops[ops.index(0xf1)+1:]
    assert post.index(0x47) < post.index(0x55) and post.count(0x55) == 2
    recipient = (0xcafe).to_bytes(20, "big")
    state.set_storage(account, 0, 7)
    state.set_balance(account, 11)
    state.set_balance(recipient, 1)
    # The recipient calls increment() with one wei before returning to notify().
    child = (b"\x63" + keccak(b"increment()")[:4] + bytes.fromhex("60e01b5f525f5f60045f6001")
             + b"\x73" + account + bytes.fromhex("5af100"))
    state.set_code(recipient, child)
    payload = keccak(b"notify(address)")[:4] + recipient.rjust(32, b"\0")

    def notify(static=False):
        return vm.apply_message(state, Message(1_000_000, account, sender, 0, payload, runtime, is_static=static), tx)

    assert not notify().is_error
    assert state.get_storage(account, 0) == 15
    assert state.get_storage(account, 1) == state.get_balance(account) == 12
    state.set_code(recipient, bytes.fromhex("60ab5f5360015ffd"))
    refused = notify()
    assert refused.is_error and refused.output == b"\xab"
    state.set_code(recipient, b"\x00")
    assert notify(static=True).is_error and state.get_storage(account, 0) == 15


def check_batch(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    assert artifact["manifest"]["validationScope"] == "ordered-payment-batch-v10"
    first, second = ((0xcafe + i).to_bytes(20, "big") for i in range(2))
    amount = (4).to_bytes(32, "big")
    payload = keccak(b"distribute(address,address,uint256)")[:4] + first.rjust(32, b"\0") + second.rjust(32, b"\0") + amount

    # Each recipient logs one marker. The first also calls touch() on the parent.
    marker = bytes.fromhex("5f5fa0")
    state.set_code(first, marker + b"\x63" + keccak(b"touch()")[:4] +
                   bytes.fromhex("60e01b5f525f5f60045f5f") + b"\x73" + account + bytes.fromhex("5af100"))
    state.set_code(second, marker + b"\x00")

    def call(static=False):
        return vm.apply_message(state, Message(1_000_000, account, sender, 0, payload, runtime, is_static=static), tx)

    def balances():
        return tuple(state.get_balance(who) for who in (account, first, second))

    state.set_balance(account, 10)
    paid = call()
    topic = int.from_bytes(keccak(b"Sent(address,uint256)"), "big")
    assert not paid.is_error and balances() == (2, 4, 4) and state.get_storage(account, 0) == 5
    assert paid.get_log_entries() == (
        (first, (), b""), (account, (topic, int.from_bytes(first, "big")), amount),
        (second, (), b""), (account, (topic, int.from_bytes(second, "big")), amount))
    # Enough ETH for the first payment alone. Its callback and logs roll back.
    state.set_balance(account, 7)
    state.set_storage(account, 0, 91)
    short = call()
    assert short.is_error and short.output == b"" and not short.get_log_entries()
    assert balances() == (7, 4, 4) and state.get_storage(account, 0) == 91
    state.set_balance(account, 10)
    state.set_code(second, bytes.fromhex("60ab5f5360015ffd"))
    refused = call()
    assert refused.is_error and refused.output == b"\xab" and not refused.get_log_entries()
    assert call(static=True).is_error and balances() == (10, 4, 4) and state.get_storage(account, 0) == 91


def check_typed_constructor(artifact):
    from eth_abi import encode

    kinds = ["address", "bool", "bytes32", "int256", "uint256", "bool"]
    ctor, = (item for item in artifact["abi"] if item["type"] == "constructor")
    assert ctor["stateMutability"] == "payable"
    assert [p["type"] for p in ctor["inputs"]] == kinds
    assert [p["name"] for p in ctor["inputs"]] == ["who", "on", "digest", "offset", "n", "unused"]
    solidity = check_solc_layout(artifact, """
        address owner; bool enabled; bool neighbor; uint256 bits; uint256 signed; uint256 amount; uint256 flag_word;
        constructor(address who, bool on, bytes32 digest, int256 offset, uint256 n, bool) payable {
            neighbor = true;
            owner = who;
            enabled = on;
            bits = uint256(digest);
            signed = uint256(offset);
            amount = n;
            flag_word = on ? 1 : 0;
        }
    """, bytecode=True)
    for who, flag, signed, n in ((bytes(20), False, 0, 0), (bytes(range(20)), True, -1, 7),
                                 (b"\xff"*20, False, -(2**255), 2**256-1),
                                 (b"\x80"+bytes(19), True, 2**255-1, 2**255)):
        digest = bytes((i+n) % 256 for i in range(32))
        data = encode(kinds, [who, flag, digest, signed, n, not flag])
        expected = [int.from_bytes(who, "big") | (int(flag) << 160) | (1 << 168),
                    int.from_bytes(digest, "big"), signed % 2**256, n, int(flag)]
        for image in (artifact, solidity) if solidity else (artifact,):
            state, account, sender, tx, vm, _ = deploy_cancun(image, data, 17, reject_trailing=image is artifact)
            assert [state.get_storage(account, i) for i in range(len(expected))] == expected
            assert state.get_balance(account) == 17
            for i, invalid in ((0, 1 << 160), (0, 2**256-1), (1, 2), (5, 1 << 255)):
                dirty = data[:32*i] + invalid.to_bytes(32, "big") + data[32*i+32:]
                code = bytes.fromhex(image["bytecode"][2:]) + dirty
                target = (0xDEAD).to_bytes(20, "big")
                failed = vm.apply_create_message(state, Message(5_000_000, b"", sender, 0, b"", code,
                                                                 create_address=target), tx)
                assert failed.is_error and not state.get_code(target) and state.get_storage(target, 0) == 0


def check_constructor_events(artifact):
    from eth._utils.address import generate_contract_address
    from eth_abi import decode, encode

    reference = check_solc_layout(artifact, """
        uint256 saved;
        event Proposed(address indexed owner,uint256 amount,bool approved,bytes32 indexed digest,int256 indexed delta);
        event Committed(uint256 indexed limit,int256 delta);
        event LaunchComplete();
        event Funded(uint256 payment,bool marker,bytes32 fixedWord,int256 baseline);
        error AboveLimit(uint256 requested,uint256 limit);
        constructor(uint256 n,uint256 cap,address owner,bool approved,bytes32 digest,int256 delta) payable {
            emit Proposed(owner,n,approved,digest,delta);
            saved=n;
            if (n>cap) revert AboveLimit(n,cap);
            emit Committed(cap,delta);
            emit LaunchComplete();
            emit Funded(msg.value,true,bytes32(uint256(1)),int256(0));
        }
        function current() external view returns(uint256) {return saved;}
        function spawn(bytes memory image,bool bubble) external payable returns (address target,bytes memory reason) {
            assembly { target := create(callvalue(),add(image,32),mload(image)) }
            if (target==address(0)) {
                assembly {
                    reason := mload(0x40)
                    mstore(reason,returndatasize())
                    returndatacopy(add(reason,32),0,returndatasize())
                    mstore(0x40,add(add(reason,32),and(add(returndatasize(),31),not(31))))
                    if bubble { revert(add(reason,32),mload(reason)) }
                }
            }
        }
    """,bytecode=True)
    kinds=["uint256","uint256","address","bool","bytes32","int256"]
    owner=(2**159+29).to_bytes(20,"big")
    digest=keccak(b"creation log")
    state,_,sender,tx,vm,_=deploy_cancun(artifact,encode(kinds,[0,0,owner,False,digest,0]))
    state.set_balance(sender,10_000)
    if not reference:
        return
    factory=bytes.fromhex("55"*20)
    factory_code=bytes.fromhex(reference["deployedBytecode"][2:])
    state.set_code(factory,factory_code)
    def topic(sig):
        return int.from_bytes(keccak(sig.encode()),"big")
    def attempt(image,data,bubble,pay):
        target=generate_contract_address(factory,state.get_nonce(factory))
        state.set_balance(target,7)
        payload=keccak(b"spawn(bytes,bool)")[:4]+encode(["bytes","bool"],[bytes.fromhex(image["bytecode"][2:])+data,bubble])
        result=vm.apply_message(state,Message(2_000_000,factory,sender,pay,payload,factory_code),tx)
        assert len(result.children)==1 and result.children[0].msg.storage_address==target
        return target,result
    for image in (artifact,reference):
        for n,cap,flag,delta in [(0,0,False,0),(1,4,True,-1),(2**256-1,2**256-1,False,-(2**255))]:
            data=encode(kinds,[n,cap,owner,flag,digest,delta])
            target,result=attempt(image,data,False,13)
            assert not result.is_error and decode(["address","bytes"],result.output)==("0x"+target.hex(),b"")
            expected=(
                (target,(topic("Proposed(address,uint256,bool,bytes32,int256)"),int.from_bytes(owner,"big"),
                         int.from_bytes(digest,"big"),delta%(2**256)),encode(["uint256","bool"],[n,flag])),
                (target,(topic("Committed(uint256,int256)"),cap),encode(["int256"],[delta])),
                (target,(topic("LaunchComplete()"),),b""),
                (target,(topic("Funded(uint256,bool,bytes32,int256)"),),encode(["uint256","bool","bytes32","int256"],[13,True,(1).to_bytes(32,"big"),0])),
            )
            assert result.get_log_entries()==expected and result.children[0].get_log_entries()==expected
            assert state.get_storage(target,0)==n and state.get_balance(target)==20
            assert state.get_code(target)==bytes.fromhex(image["deployedBytecode"][2:])
        for bubble in (False,True):
            bad=encode(kinds,[3,2,owner,True,digest,17]); target,result=attempt(image,bad,bubble,13)
            reason=keccak(b"AboveLimit(uint256,uint256)")[:4]+encode(["uint256","uint256"],[3,2])
            assert result.children[0].is_error and result.children[0].output==reason
            assert result.is_error==bubble and result.output==(reason if bubble else encode(["address","bytes"],[bytes(20),reason]))
            assert result.get_log_entries()==() and result.children[0].get_log_entries()==()
            assert state.get_storage(target,0)==0 and state.get_balance(target)==7 and state.get_code(target)==b""
        dirty=bytearray(encode(kinds,[1,2,owner,False,digest,5]))
        dirty[3*32+31]=2
        _,failure=attempt(image,bytes(dirty),True,0)
        assert failure.is_error and failure.output==b"" and failure.get_log_entries()==()


def check_guarded_init(artifact):
    from eth._utils.address import generate_contract_address
    from eth_abi import encode

    solidity = check_solc_layout(artifact, """
        uint256 amount; uint256 limit; uint256 paid;
        error AboveLimit(uint256 requested,uint256 limit);
        constructor(uint256 requested,uint256 maximum) payable {
            amount=requested;
            if (requested>maximum) revert AboveLimit(requested,maximum);
            limit=maximum; paid=msg.value;
        }
        function current() external view returns(uint256) { return amount; }
    """, bytecode=True)
    ctor, = [x for x in artifact["abi"] if x["type"]=="constructor"]
    assert ctor["stateMutability"]=="payable" and [x["type"] for x in ctor["inputs"]]==["uint256","uint256"]
    error, = [x for x in artifact["abi"] if x["type"]=="error"]
    assert error["name"]=="AboveLimit" and [x["type"] for x in error["inputs"]]==["uint256","uint256"]
    # The factory accepts raw initcode, forwards CALLVALUE to CREATE and bubbles the child's revert data.
    factory_code=bytes.fromhex("365f5f37365f34f080156013575f5260205ff35b503d5f5f3e3d5ffd")
    for image in [artifact]+([solidity] if solidity else []):
        state= CancunVM.get_state_class()(AtomicDB(),ExecutionContext(bytes(20),0,1,0,bytes(32),30_000_000,[],1,0,0),BLANK_ROOT_HASH)
        factory=(0xfac7).to_bytes(20,"big")
        sender=(0xabba).to_bytes(20,"big")
        state.set_code(factory,factory_code)
        state.set_balance(sender,1_000_000)
        creation=bytes.fromhex(image["bytecode"][2:])
        runtime=bytes.fromhex(image["deployedBytecode"][2:])
        tx=BaseTransactionContext(0,sender)
        def create(arguments, payment):
            target=generate_contract_address(factory,state.get_nonce(factory))
            state.set_balance(target,29)
            prior=state.get_balance(sender)
            result=state.computation_class.apply_message(state,Message(1_000_000,factory,sender,payment,creation+arguments,factory_code),tx)
            assert len(result.children)==1 and result.children[0].msg.storage_address==target
            if result.is_error:
                assert state.get_code(target)==b"" and state.get_balance(target)==29 and state.get_nonce(target)==0
                assert all(state.get_storage(target,i)==0 for i in range(3)) and state.get_balance(sender)==prior
            else:
                assert result.output==bytes(12)+target and state.get_balance(target)==29+payment
                assert state.get_code(target)==runtime and state.get_balance(sender)==prior-payment
            return target,result
        for requested,maximum,payment in [(0,0,0),(1,0,19),(2**256-1,0,3),(5,9,13),(2**256-1,2**256-1,17)]:
            data=encode(["uint256","uint256"],[requested,maximum])
            target,result=create(data,payment)
            if requested>maximum:
                assert result.is_error and result.output==keccak(b"AboveLimit(uint256,uint256)")[:4]+data
            else:
                assert not result.is_error and [state.get_storage(target,i) for i in range(3)]==[requested,maximum,payment]
                got=state.computation_class.apply_message(state,Message(100_000,target,sender,0,keccak(b"current()")[:4],runtime,is_static=True),tx)
                assert not got.is_error and int.from_bytes(got.output,"big")==requested
        for bad in [bytes(63)] + ([bytes(65)] if image is artifact else []):
            _,failure=create(bad,3)
            assert failure.is_error and failure.output==b""


def check_constructor(artifact, payable):
    from eth_abi import encode

    spec, = (item for item in artifact["abi"] if item["type"] == "constructor")
    assert spec["stateMutability"] == ("payable" if payable else "nonpayable")
    assert spec["inputs"] == [{"name": "start", "type": "uint256"}, {"name": "end", "type": "uint256"}]
    raw = bytes.fromhex(artifact["bytecode"][2:])
    for a, b in [(0, 0), (2**256 - 1, 1 << 255), (243, 10)]:
        data = encode(["uint256", "uint256"], [a, b])
        value = 19 if payable else 0
        state, account, sender, tx, vm, _ = deploy_cancun(artifact, data, value)
        assert [state.get_storage(account, i) for i in range(4)] == [a, b, value, 2**256 - 1]
        assert state.get_balance(account) == value
        for invalid in (b"", data[:-1], data + bytes(32)):
            msg = Message(5_000_000, b"", sender, 0, b"", raw + invalid,
                          create_address=(0xbeef).to_bytes(20, "big"))
            assert vm.apply_create_message(state, msg, tx).is_error
        if not payable:
            state.set_balance(sender, 19)
            msg = Message(5_000_000, b"", sender, 19, b"", raw + data,
                          create_address=(0xbeef).to_bytes(20, "big"))
            assert vm.apply_create_message(state, msg, tx).is_error


def instructions(code):
    pc = 0
    while pc < len(code):
        yield pc
        op = code[pc]
        pc += 1 + (op - 0x5f if 0x60 <= op <= 0x7f else 0)


def check_bit_layout(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    maximum = 2**256 - 1
    opcodes = [runtime[pc] for pc in instructions(runtime)]
    assert opcodes.count(0x18) == 2  # One XOR for blend and one for sample.
    assert opcodes.count(0x19) == 2  # One NOT for each, independent of word width.
    words = [0, maximum, int("a5" * 32, 16), int("5a" * 32, 16)] + [1 << i for i in range(256)]
    for x in words:
        expected = {
            "lower": x >> 2,
            "high_to_low": x >> 255,
            "low_to_high": (x & 1) << 255,
            "raised": ((x & ~1) << 1 | 1) & maximum,
            "rotated": (x & ~7) | (x & 3) << 1 | (x >> 2 & 1),
            "selected": (x & 1) << 2 | 2 | (x >> 2 & 1),
        }
        for name, value in expected.items():
            data = keccak(f"{name}(uint256)".encode())[:4] + x.to_bytes(32, "big")
            result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=True), tx)
            assert not result.is_error and int.from_bytes(result.output, "big") == value

        # Exercise every input position on each side and independently vary
        # the two low bits that feed the cross-position sample circuit.
        for y in (x, maximum ^ x, (x >> 1) | ((x & 1) << 255)):
            results = {
                "blend": (x & y) ^ (maximum ^ (x | y)),
                "sample": ((x >> 1 ^ y) & 1) | ((~x & 1) << 1),
            }
            for name, value in results.items():
                data = keccak(f"{name}(uint256,uint256)".encode())[:4] + x.to_bytes(32, "big") + y.to_bytes(32, "big")
                msg = Message(500_000, account, sender, 0, data, runtime, is_static=True)
                result = vm.apply_message(state, msg, tx)
                assert not result.is_error and result.output == value.to_bytes(32, "big")


def check_helpers(artifact, low_bit=lambda x: x & 1):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    modulus = 1 << 256

    def invoke(signature, args, static=False):
        calldata = keccak(signature.encode())[:4] + b"".join(n.to_bytes(32, "big") for n in args)
        result = vm.apply_message(state, Message(500_000, account, sender, 0, calldata, runtime, is_static=static), tx)
        assert not result.is_error
        return result.output

    assert int.from_bytes(invoke("maximum()", [], True), "big") == modulus - 1
    assert int.from_bytes(invoke("five()", [], True), "big") == 5
    assert int.from_bytes(invoke("mask()", [], True), "big") == modulus - (1 << 32) + 0x12345678
    x = (1 << 255) + 3
    for left, right in [(0, 0), (0, 255), (7, 1), (255, 255), (256, 3), (2, 256), (modulus - 1, 0)]:
        value = 0 if left >= 256 or right >= 256 else ((x << left) % modulus) >> right
        assert int.from_bytes(invoke("shifted(uint256,uint256,uint256)", [x, left, right], True), "big") == value
    alternating = int("55" * 32, 16)
    for word in (0, 1, 2, 3, 1 << 255, modulus - 1, alternating, alternating ^ (modulus - 1)):
        assert int.from_bytes(invoke("low_bit(uint256)", [word], True), "big") == low_bit(word)
        assert int.from_bytes(invoke("flagged_alternating(uint256)", [word], True), "big") == ((word & alternating) | 1)
    state.set_storage(account, 0, 17)
    expected = 17
    for x, y in [(7, 3), (0, 1), (modulus - 1, modulus - 1), (19, 1 << 255)]:
        difference = invoke("rearranged(uint256,uint256)", [x, y], True)
        assert int.from_bytes(difference, "big") == (x - y) % modulus
        total = invoke("complement_sum(uint256,uint256)", [x, y], True)
        assert int.from_bytes(total, "big") == (~x + y) % modulus
        preserved = invoke("retained(uint256,uint256)", [x, y], True)
        assert int.from_bytes(preserved, "big") == ~x % modulus
        masked = invoke("masked(uint256,uint256,uint256)", [x, y, 0xFEED], True)
        assert int.from_bytes(masked, "big") == ((x & ~y) ^ (0xFEED | y))
        result = invoke("adjusted_value(uint256,uint256)", [x, y], True)
        assert int.from_bytes(result, "big") == (x - 2 * y) % modulus
        assert int.from_bytes(invoke("lower(uint256,uint256)", [x, y], True), "big") == min(x, y)
        assert int.from_bytes(invoke("when_equal(uint256,uint256)", [x, y], True), "big") == (x if x == y else 0)
        assert invoke("adjust(uint256)", [x]) == b""
        expected = (expected - 4 * x) % modulus
        assert state.get_storage(account, 0) == expected


def check_tagged(artifact):
    from eth_abi import encode

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    modulus = 1 << 256
    for a, b in [(0, 0), (1, 3), (3, 1), (1 << 255, 1 << 255), (modulus - 1, 3)]:
        for flag in (False, True):
            data = keccak(b"evaluate(bool,uint256,uint256)")[:4] + encode(["bool", "uint256", "uint256"], [flag, a, b])
            message = Message(500_000, account, sender, 0, data, runtime, is_static=True)
            result = vm.apply_message(state, message, tx)
            expected = a + b if flag else ~a
            assert not result.is_error and int.from_bytes(result.output, "big") == expected % modulus
            for signature, types, values, answer in (
                ("matched(bool,uint256,uint256)", ["bool","uint256","uint256"], [flag,a,b], expected % modulus),
                ("fallback(bool,uint256)", ["bool","uint256"], [flag,a], 0 if flag else a),
            ):
                data = keccak(signature.encode())[:4] + encode(types, values)
                result = vm.apply_message(state, Message(500_000,account,sender,0,data,runtime,is_static=True),tx)
                assert not result.is_error and result.output == encode(["uint256"], [answer]), signature
        data = keccak(b"ordered(uint256,uint256)")[:4] + encode(["uint256", "uint256"], [a, b])
        result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=True), tx)
        expected = a + b if a < b else ~a
        assert not result.is_error and int.from_bytes(result.output, "big") == expected % modulus
        for pivot in (b, (b + 1) % modulus):
            data = keccak(b"nested(uint256,uint256,uint256)")[:4] + encode(["uint256"] * 3, [a, b, pivot])
            result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=True), tx)
            expected = a + b if pivot == b else ~(a if a < b else b)
            assert not result.is_error and int.from_bytes(result.output, "big") == expected % modulus


def check_signed(artifact):
    from eth_abi import decode, encode

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    methods = {item["name"]: item for item in artifact["abi"] if item["type"] == "function"}
    assert [p["type"] for p in methods["least"]["inputs"]] == ["int256", "int256"]
    assert methods["least"]["outputs"][0]["type"] == "int256"
    assert methods["bits"]["outputs"][0]["type"] == "uint256"

    def invoke(name, args, static=True):
        method = methods[name]
        types = [p["type"] for p in method["inputs"]]
        signature = f"{name}({','.join(types)})"
        calldata = keccak(signature.encode())[:4] + encode(types, args)
        result = vm.apply_message(state, Message(500_000, account, sender, 0, calldata, runtime, is_static=static), tx)
        assert not result.is_error
        return decode([p["type"] for p in method["outputs"]], result.output)

    modulus = 1 << 256
    edge_values = [-(1 << 255), -(1 << 255) + 1, -2, -1, 0, 1, 1 << 200, (1 << 255) - 1]
    for x in edge_values:
        assert invoke("bits", [x]) == (x % modulus,)
        assert invoke("save", [x], False) == ()
        assert state.get_storage(account, 0) == x % modulus
        assert invoke("stored", []) == (x,)
        expected = (x + 33 + (1 << 255)) % modulus - (1 << 255)
        assert invoke("with_length", [x, bytes(33), bytes(20)]) == (expected,)
        for y in edge_values:
            assert invoke("above", [x, y]) == (x > y,)
            assert invoke("below", [x, y]) == (x < y,)
            assert invoke("inside", [x, y, 1]) == (y <= x < 1,)
            assert invoke("select_signed", [False, x, y]) == (y,)
            assert invoke("select_signed", [True, x, y]) == (x,)
            assert invoke("least", [x, y]) == (min(x, y),)
            assert invoke("greater", [x, y]) == (int(x > y),)

    for data in [keccak(b"least(uint256,uint256)")[:4] + bytes(64),
                 keccak(b"least(int256,int256)")[:4] + bytes(63)]:
        result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=True), tx)
        assert result.is_error


def check_kernel_send(artifact):
    code = bytes.fromhex(artifact["deployedBytecode"][2:])
    ops = [code[pc] for pc in instructions(code)]
    # The checked payment is evaluated on symbolic pre-state. Its captured
    # amount stays on the stack through the store, then uses the common CALL.
    assert ops.index(0xa1) < ops.index(0x55) < ops.index(0xf1) and 0x51 not in ops[:ops.index(0xf1)]
    reference = check_solc_layout(artifact, """
        uint256 marker;
        event Prepared(uint256 marker);
        function pay(address payable to, uint256 delta) external payable {
            uint256 prior = marker;
            unchecked { marker = prior + delta; }
            emit Prepared(marker);
            send_(to,prior);
        }
        function relay(address payable to, uint256 amount) external { send_(to,amount); }
        function touch(address payable to) external { marker = marker; send_(to,0); }
        function set(uint256 v) external { marker = v; }
        function resume(address payable to, uint256 delta) external {
            unchecked {
                uint256 prior = marker;
                marker = prior + delta;
                send_(to,prior);
                marker = marker - prior + address(this).balance;
            }
        }
        function resume_identical(address payable to) external {send_(to,0); marker = marker;}
        function send_(address payable to, uint256 amount) private {
            (bool ok,bytes memory reason) = to.call{value:amount}("");
            if (reason.length > 4096) revert();
            if (!ok) assembly { revert(add(reason,32),mload(reason)) }
        }
    """, bytecode=True)
    for image in [artifact] + ([reference] if reference else []):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=image is artifact)
        peer = (0xcafe).to_bytes(20, "big")
        prepared = int.from_bytes(keccak(b"Prepared(uint256)"), "big")
        observations = []

        class Observer(vm):
            @classmethod
            def apply_computation(cls, state, message, transaction_context, parent_computation=None):
                if message.to == peer:
                    observations.append((message.data_as_bytes, message.value, message.is_static,
                                         state.get_storage(account, 0), state.get_balance(account),
                                         state.get_balance(peer), parent_computation.get_log_entries()))
                return super().apply_computation(state, message, transaction_context, parent_computation)

        def call(name, args, *, static=False, value=0):
            observations.clear()
            data = keccak(name.encode())[:4] + peer.rjust(32, b"\0")
            data += b"".join(a.to_bytes(32, "big") for a in args)
            msg = Message(1_000_000, account, sender, value, data, runtime, is_static=static)
            return Observer.apply_message(state, msg, tx)

        state.set_balance(sender, 100)
        state.set_balance(account, 40)
        state.set_storage(account, 0, 5)
        # The recipient calls back to replace the stored marker with 17.
        def callback(restored):
            return (b"\x63" + keccak(b"set(uint256)")[:4] + bytes.fromhex("60e01b5f52") +
                    bytes((0x60, restored)) + bytes.fromhex("6004525f5f60245f5f") +
                    b"\x73" + account + bytes.fromhex("5af15000"))
        state.set_code(peer, callback(17))
        result = call("pay(address,uint256)", [8], value=3)
        event = (account, (prepared,), (13).to_bytes(32,"big"))
        assert not result.is_error and result.get_log_entries() == (event,)
        assert observations == [(b"",5,False,13,38,5,(event,))]
        assert state.get_storage(account,0) == 17 and state.get_balance(account) == 38

        # A failed recipient runs against the new marker and the debited
        # balance, then its revert restores the parent state, logs and funds.
        state.set_code(peer, bytes.fromhex("60ab5f5360015ffd"))
        result = call("pay(address,uint256)", [2])
        event = (account, (prepared,), (19).to_bytes(32,"big"))
        assert result.is_error and result.output == b"\xab" and not result.get_log_entries()
        assert observations == [(b"",17,False,19,21,22,(event,))]
        assert state.get_storage(account,0) == 17 and state.get_balance(peer) == 5
        assert call("relay(address,uint256)", [39]).is_error and not observations
        state.set_code(peer,b"\x00")
        assert not call("relay(address,uint256)", [0], static=True).is_error
        assert observations == [(b"",0,True,17,38,5,())]
        assert call("relay(address,uint256)", [1], static=True).is_error and not observations
        assert call("touch(address)", [], static=True).is_error and not observations
        # An identity write in the continuation must still fault *after* the
        # zero-value static call. The recipient sees the original state.
        assert call("resume_identical(address)", [], static=True).is_error
        assert observations == [(b"",0,True,17,38,5,())]

        state.set_code(peer,callback(5))
        result = call("resume(address,uint256)", [3])
        assert not result.is_error and observations == [(b"",17,False,20,21,22,())]
        assert state.get_storage(account,0) == (5-17+21) and state.get_balance(account)==21
        state.set_code(peer,bytes.fromhex("60ab5f5360015ffd"))
        result = call("resume(address,uint256)", [1])
        assert result.is_error and result.output == b"\xab"
        assert observations == [(b"",9,False,10,12,31,())]
        assert state.get_storage(account,0)==9 and state.get_balance(account)==21
        for size in (4096, 4097):
            for failed in (False, True):
                stop = 0xfd if failed else 0xf3
                state.set_code(peer, b"\x61" + size.to_bytes(2,"big") + bytes((0x5f, stop)))
                result = call("relay(address,uint256)", [0])
                assert result.is_error == (failed or size > 4096)
                assert result.output == (bytes(size) if failed and size == 4096 else b"")


def check_event_history(artifact):
    # Both logs and storage are lowered from record's checked Emitted value.
    code = bytes.fromhex(artifact["deployedBytecode"][2:])
    ops = [code[pc] for pc in instructions(code)]
    assert [op for op in ops if op in (0xa1, 0xa4, 0x55)] == [0xa4, 0xa1, 0xa4, 0x55, 0xa1]
    reference = check_solc_layout(artifact, """
        uint256 value;
        event Changed(uint256 indexed previous, uint256 current, uint256 indexed increment, uint256 total, uint256 indexed payment);
        event Checkpoint();
        function checkpoint() external { emit Checkpoint(); }
        function record(uint256 delta) external payable { unchecked {
            uint256 before_ = value;
            value += delta;
            emit Changed(before_, value, delta, before_, msg.value);
            emit Checkpoint();
            value += msg.value;
            emit Changed(delta, value, before_, value, msg.value);
        } }
    """, bytecode=True)
    changed = int.from_bytes(keccak(b"Changed(uint256,uint256,uint256,uint256,uint256)"), "big")
    checkpoint = int.from_bytes(keccak(b"Checkpoint()"), "big")
    for image in [artifact] + ([reference] if reference else []):
        state, contract, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=image is artifact)
        ping = keccak(b"checkpoint()")[:4]
        assert vm.apply_message(state, Message(500_000, contract, sender, 0, ping, runtime, is_static=True), tx).is_error
        assert vm.apply_message(state, Message(500_000, contract, sender, 0, ping, runtime), tx).get_log_entries() == ((contract, (checkpoint,), b""),)
        state.set_balance(sender, 100)
        for before, delta, value in ((7, 3, 11), ((1 << 256) - 2, 1, 5), (0, 0, 0)):
            state.set_storage(contract, 0, before)
            calldata = keccak(b"record(uint256)")[:4] + delta.to_bytes(32, "big")
            static = vm.apply_message(state, Message(500_000, contract, sender, 0, calldata, runtime, is_static=True), tx)
            assert static.is_error and not static.get_log_entries() and state.get_storage(contract, 0) == before
            result = vm.apply_message(state, Message(500_000, contract, sender, value, calldata, runtime), tx)
            mid = (before + delta) % (1 << 256)
            final = (mid + value) % (1 << 256)
            assert not result.is_error and state.get_storage(contract, 0) == final
            assert result.get_log_entries() == (
                (contract, (changed, before, delta, value), mid.to_bytes(32,"big") + before.to_bytes(32,"big")),
                (contract, (checkpoint,), b""),
                (contract, (changed, delta, before, value), final.to_bytes(32,"big") * 2),
            )


def check_typed_events(artifact):
    from eth_abi import encode

    kinds = ["bool", "int256", "bytes32"]
    abi = {item.get("name"): item for item in artifact["abi"]}
    for name, indexed in (("Indexed", True), ("Recorded", False)):
        event = abi[name]
        assert event["type"] == "event" and not event["anonymous"]
        assert [f["type"] for f in event["inputs"]] == kinds
        assert [f["indexed"] for f in event["inputs"]] == [indexed] * len(kinds)
    assert abi["Refused"]["type"] == "error" and [f["type"] for f in abi["Refused"]["inputs"]] == kinds
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    def invoke(signature, payload):
        return vm.apply_message(state, Message(500_000, account, sender, 0,
                                keccak(signature.encode())[:4] + payload, runtime), tx)
    indexed_topic, recorded_topic = (int.from_bytes(keccak((name+"(bool,int256,bytes32)").encode()), "big")
                                     for name in ("Indexed","Recorded"))
    for values in ((False, -(2**255), bytes(31)+b"\xff"), (True, -1, bytes(range(32))),
                   (False, 0, bytes(32)), (True, 2**255-1, b"\xff"*32)):
        payload = encode(kinds, values)
        emitted = invoke("publish(bool,int256,bytes32)", payload)
        fields = tuple(int.from_bytes(payload[i:i+32], "big") for i in range(0,len(payload),32))
        assert not emitted.is_error and emitted.get_log_entries() == (
            (account,(indexed_topic,*fields),b""), (account,(recorded_topic,),payload))
        ok = invoke("require_one(uint256,bool,int256,bytes32)", encode(["uint256"],[3])+payload)
        assert not ok.is_error and state.get_storage(account,0) == 1
        failed = invoke("require_one(uint256,bool,int256,bytes32)", bytes(32)+payload)
        assert failed.is_error and failed.output == keccak(b"Refused(bool,int256,bytes32)")[:4] + payload
        assert not failed.get_log_entries() and state.get_storage(account,0) == 1
    malformed = (2).to_bytes(32,"big") + bytes(64)
    bad = invoke("publish(bool,int256,bytes32)", malformed)
    assert bad.is_error and not bad.get_log_entries()
    assert invoke("require_one(uint256,bool,int256,bytes32)", bytes(32)+malformed).output == b""


def check_bool(artifact):
    from eth_abi import encode

    assert artifact["manifest"]["validationScope"] == "bool-abi-v14"
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    methods = {m["name"]: m for m in artifact["abi"] if m["type"] == "function"}
    assert [p["type"] for p in methods["mixed"]["inputs"]] == ["bool", "address", "bytes", "bool"]
    assert methods["mixed"]["outputs"][0]["type"] == methods["echo"]["inputs"][0]["type"] == "bool"
    assert methods["choose"]["outputs"][0]["type"] == "uint256"

    def invoke(signature, payload, static=True):
        data = keccak(signature.encode())[:4] + payload
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)

    def returned(signature, types, values, result_type, expected):
        result = invoke(signature, encode(types, values))
        assert not result.is_error and result.output == encode([result_type], [expected]), signature

    for flag in (False, True):
        returned("echo(bool)", ["bool"], [flag], "bool", flag)
        returned("invert(bool)", ["bool"], [flag], "bool", not flag)
        returned("converted(bool)", ["bool"], [flag], "uint256", int(flag))
        saved = invoke("save(bool)", encode(["bool"], [flag]), False)
        assert not saved.is_error and state.get_storage(account, 0) == int(flag)
        returned("choose(bool,uint256)", ["bool", "uint256"], [flag, 73], "uint256", 73 if flag else int(flag))
        for left, right in ((0,0), (2**256-1,1), (1,2**255)):
            returned("classify(uint256,uint256)", ["uint256","uint256"], [left,right], "uint256",
                     1 if left < right else int(flag))
        for other in (False, True):
            for data in (b"", b"abc", bytes(33)):
                returned("mixed(bool,address,bytes,bool)", ["bool", "address", "bytes", "bool"],
                         [flag, bytes(20), data, other], "bool", other if flag else len(data) == 0)

    for left, right in ((0, 0), (2**256-1, 1), (1, 2**255), (2**255, 2**255)):
        for method, expected in (("equals", left == right), ("below", left < right)):
            returned(method + "(uint256,uint256)", ["uint256", "uint256"], [left, right], "bool", expected)

    mixed = encode(["bool", "address", "bytes", "bool"], [True, bytes(20), b"x", False])
    for invalid in (2, 255, 256, 1 << 255, 2**256-1):
        word = invalid.to_bytes(32, "big")
        assert invoke("echo(bool)", word).is_error
        assert invoke("save(bool)", word, False).is_error and state.get_storage(account, 0) == 1
        for offset in (0, 96):
            malformed = mixed[:offset] + word + mixed[offset+32:]
            assert invoke("mixed(bool,address,bytes,bool)", malformed).is_error
    assert invoke("echo(uint256)", bytes(32)).is_error
    assert invoke("echo(bool)", bytes(31)).is_error
    assert invoke("echo(bool)", bytes(33)).is_error


def check_bytes32(artifact):
    from eth_abi import encode

    assert artifact["manifest"]["validationScope"] == "fixed-bytes32-abi-v13"

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    methods = {m["name"]: m for m in artifact["abi"] if m["type"] == "function"}
    assert methods["echo"]["inputs"][0]["type"] == methods["echo"]["outputs"][0]["type"] == "bytes32"
    assert [p["type"] for p in methods["append_size"]["inputs"]] == ["bytes", "bytes32", "address"]
    assert methods["offset"]["outputs"][0]["type"] == "uint256"

    def invoke(signature, types, values, static=True):
        data = keccak(signature.encode())[:4] + encode(types, values)
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)

    owner = bytes.fromhex("1234" + "00" * 17 + "ab")
    for value in (bytes(32), bytes(range(32)), b"\x80" + bytes(31), b"\xff" * 32):
        integer = int.from_bytes(value, "big")
        echo = invoke("echo(bytes32)", ["bytes32"], [value])
        assert not echo.is_error and echo.output == value
        saved = invoke("save(bytes32)", ["bytes32"], [value], False)
        assert not saved.is_error and state.get_storage(account, 0) == integer
        stored = invoke("stored()", [], [])
        assert not stored.is_error and stored.output == value
        offset = invoke("offset(address,bytes32,uint256)", ["address", "bytes32", "uint256"], [owner, value, 1])
        assert not offset.is_error and int.from_bytes(offset.output, "big") == (integer + 1) % 2**256
        for size in (0, 1, 33):
            mixed = invoke("append_size(bytes,bytes32,address)", ["bytes", "bytes32", "address"],
                           [bytes(size), value, owner])
            assert not mixed.is_error and mixed.output == ((integer + size) % 2**256).to_bytes(32, "big")

    assert invoke("echo(uint256)", ["uint256"], [0]).is_error
    assert invoke("echo(bytes32)", [], []).is_error
    assert invoke("offset(address,bytes32,uint256)", ["uint256", "bytes32", "uint256"],
                  [1 << 160, bytes(32), 0]).is_error


def check_bytes(artifact):
    from eth_abi import encode

    assert artifact["manifest"]["validationScope"] == "keccak-abi-bytes-v1"

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    def invoke(signature, payload, static=False):
        return vm.apply_message(state, Message(1_000_000,account,sender,0,keccak(signature.encode())[:4]+payload,runtime,is_static=static),tx)
    owner = (0xf00d).to_bytes(20,"big")
    for n in (0, 1, 31, 32, 33, 63, 64, 65, 257):
        a, b = bytes(range(97)), bytes(i % 256 for i in range(n))
        both = encode(["bytes","bytes"], [a,b])
        echoed = invoke("echo(bytes,bytes)", both, True)
        assert not echoed.is_error and echoed.output == encode(["bytes"], [b])
        size = invoke("size(bytes)", encode(["bytes"], [b]), True)
        assert not size.is_error and int.from_bytes(size.output,"big") == n
        data = encode(["bytes","address","bytes"], [a,owner,b])
        assert not invoke("record(bytes,address,bytes)", data).is_error
        assert state.get_storage(account,0) == len(a)+n
    vectors = {
        b"": "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        b"abc": "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45",
    }
    for data, digest in vectors.items():
        result = invoke("digest(bytes)", encode(["bytes"], [data]), True)
        assert not result.is_error and result.output.hex() == digest
    for length in (31, 32, 33, 134, 135, 136, 137, 271, 272, 273):
        data = bytes(i % 256 for i in range(length))
        result = invoke("digest(bytes)", encode(["bytes"], [data]), True)
        assert not result.is_error and result.output == keccak(data)
    bad_padding = encode(["bytes"], [b"a"])[:-1] + b"\xff"
    assert invoke("digest(bytes)", bad_padding, True).is_error
    data = encode(["bytes","address","bytes"], [b"one",owner,b"two"])
    def replace(offset, value):
        return data[:offset] + value.to_bytes(32,"big") + data[offset+32:]
    for malformed in (data[:-1], data+bytes(32), replace(0, 32), replace(0, 97),
                      replace(0, 2**256-1), replace(32, 2**160), replace(64,96),
                      replace(96, 2**256-1), data[:135]+b"\xff"+data[136:], data[:-1]+b"\xff"):
        assert invoke("record(bytes,address,bytes)",malformed).is_error and state.get_storage(account,0)==354
    first, second = bytes(71), bytes(range(137))
    args = encode(["bytes","bytes"], [first,second])
    assert not invoke("remember(bytes,bytes)", args).is_error
    assert state.get_storage(account,0) == int.from_bytes(keccak(second),"big")
    assert invoke("remember(bytes,bytes)", args, True).is_error
    assert next(f for f in artifact["abi"] if f.get("name")=="echo")["outputs"][0]["type"]=="bytes"


def check_bytes_interface(artifact):
    from eth_abi import encode

    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    peer = (0x5261).to_bytes(20, "big")
    selector = lambda s: keccak(s.encode())[:4]

    def responder(first, second, fail_save=False):
        # A fetch has a 0 or 1 tag. The first word of save is a dynamic offset.
        code = bytearray()
        fixups = []
        labels = {}

        def label_address(name):
            code.append(0x61)
            fixups.append((len(code), name))
            code.extend(bytes(2))

        for tag, name in [(1, "first"), (0, "second")]:
            code.extend(bytes.fromhex("60043560") + bytes([tag, 0x14]))
            label_address(name)
            code.append(0x57)
        code.extend(bytes.fromhex("63decafbad5f526004601cfd") if fail_save else b"\x00")
        for name, payload in [("first", first), ("second", second)]:
            labels[name] = len(code)
            size = bytes([0x61]) + len(payload).to_bytes(2, "big")
            code.extend(b"\x5b" + size)
            label_address(name + "_data")
            code.extend(bytes.fromhex("5f39") + size + bytes.fromhex("5ff3"))
            labels[name + "_data"] = len(code)
            code.extend(payload)
        for offset, name in fixups:
            code[offset:offset + 2] = labels[name].to_bytes(2, "big")
        return bytes(code)

    def invoke(data):
        calldata = selector("forward(address,bytes)") + encode(["address", "bytes"], [peer, data])
        return vm.apply_message(state, Message(4_000_000, account, sender, 0, calldata, runtime), tx)

    for n in (0, 1, 31, 32, 33, 257):
        data = bytes(i % 256 for i in range(n))
        a, b = data + b"A", bytes(reversed(data)) + b"BC"
        state.set_code(peer, responder(encode(["bytes"], [a]), encode(["bytes"], [b])))
        result = invoke(data)
        assert not result.is_error and len(result.children) == 3
        fetch = selector("fetch(uint256,bytes)")
        assert result.children[0].msg.data_as_bytes == fetch + encode(["uint256", "bytes"], [1, data])
        assert result.children[1].msg.data_as_bytes == fetch + encode(["uint256", "bytes"], [0, a])
        save = selector("save(bytes,address,bytes)") + encode(["bytes", "address", "bytes"], [a, peer, b])
        assert result.children[2].msg.data_as_bytes == save
        assert state.get_storage(account, 0) == len(a) + len(b)
    state.set_code(peer, b"\x00")
    for flag, body in ((False, b""), (True, bytes(range(37)))):
        digest = bytes(range(32))
        arguments = encode(["address", "bool", "bytes", "bytes32"], [peer, flag, body, digest])
        data = selector("notify(address,bool,bytes,bytes32)") + arguments
        result = vm.apply_message(state, Message(1_000_000, account, sender, 0, data, runtime), tx)
        expected = selector("note(bool,bytes,bytes32)") + encode(["bool", "bytes", "bytes32"], [flag, body, digest])
        assert not result.is_error and result.children[0].msg.data_as_bytes == expected
    before = state.get_storage(account, 0)
    good = encode(["bytes"], [b"ok"])
    for bad in (b"", good[:-1], good + bytes(32), bytes(32) + good[32:],
                good[:32] + b"\xff" * 32 + good[64:], good[:-1] + b"\x01"):
        for i in (0, 1):
            state.set_code(peer, responder(bad if i == 0 else good, bad if i == 1 else good))
            result = invoke(b"input")
            assert result.is_error and result.output == b"" and len(result.children) == i + 1
            assert state.get_storage(account, 0) == before
    state.set_code(peer, responder(good, good, fail_save=True))
    result = invoke(b"failure")
    assert result.is_error and result.output == bytes.fromhex("decafbad")
    assert state.get_storage(account, 0) == before

    for payload_size in (4032, 4033):
        # The ABI offset and length words count towards the bound on returned bytes.
        reply = encode(["bytes"], [b"a" * payload_size])
        state.set_code(peer, responder(reply, encode(["bytes"], [b""])))
        result = invoke(b"q")
        first = result.children[0]
        assert first.msg.is_static and not first.is_error and first.output == reply
        assert result.is_error == (len(reply) > 4096)
        if result.is_error:
            assert result.output == b"" and len(result.children) == 1


def check_composed(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    oracle, recipient = [(0xcc00 + n).to_bytes(20, "big") for n in range(2)]
    calls = []

    class Observer(vm):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to in (oracle, recipient):
                calls.append((message.to, message.is_static, message.value, message.data_as_bytes))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    state.computation_class = Observer
    record = keccak(b"record(uint256)")[:4]
    query = keccak(b"quote()")[:4]
    # The static quote returns seven. The later record() call reenters the router
    # with setLast(50) so its continuation must use callback-returned storage.
    quote = bytes.fromhex("60075f5260205ff3")
    callback = (b"\x63" + keccak(b"setLast(uint256)")[:4] + bytes.fromhex("60e01b5f5260326004525f5f60245f5f")
                + b"\x73" + account + bytes.fromhex("5af15000"))
    def oracle_code(on_record):
        return bytes.fromhex("36600414") + bytes([0x60, 7 + len(on_record), 0x57]) + on_record + b"\x5b" + quote

    state.set_code(oracle, oracle_code(callback))
    data = keccak(b"route(address,address)")[:4] + oracle.rjust(32,b"\0") + recipient.rjust(32,b"\0")
    def route():
        calls.clear()
        return Observer.apply_message(state, Message(1_000_000, account, sender, 0, data, runtime), tx)

    state.set_balance(account, 20)
    assert not route().is_error
    assert calls == [(oracle, True, 0, query), (recipient, False, 7, b""), (oracle, False, 0, record + (7).to_bytes(32,"big"))]
    assert state.get_storage(account, 0) == 57 and state.get_balance(account) == 13
    state.set_code(recipient, bytes.fromhex("60ab5f5360015ffd"))
    assert not route().is_error and state.get_balance(account) == 13 and state.get_storage(account, 0) == 50
    assert calls[-1][-1] == record + bytes(32)
    state.set_balance(account, 3)
    assert not route().is_error and [c[0] for c in calls] == [oracle, oracle] and state.get_storage(account, 0) == 50
    state.set_balance(account, 20)
    state.set_code(recipient, b"\x00")
    state.set_code(oracle, oracle_code(bytes.fromhex("60cd5f5360015ffd")))
    rejected = route()
    assert rejected.is_error and rejected.output == b"\xcd"
    assert len(calls) == 3 and state.get_storage(account, 0) == 50 and state.get_balance(account) == 20
    state.set_code(oracle, b"\x00")
    assert route().is_error and calls == [(oracle, True, 0, query)]


def check_interfaces(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    oracle = (0xcafe).to_bytes(20, "big")
    seen = []

    class Observer(vm):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to == oracle:
                seen.append((message.is_static, message.value, message.data_as_bytes))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    def call(name, args, response):
        seen.clear()
        state.set_code(oracle, response)
        payload = keccak(name.encode())[:4] + b"".join(n.to_bytes(32, "big") for n in args)
        msg = Message(1_000_000, account, sender, 0, payload, runtime)
        return Observer.apply_message(state, msg, tx)

    target = int.from_bytes(oracle, "big")
    digest = (1 << 255) + 37
    for flag, signed in ((0, 1 << 255), (1, (1 << 256) - 1)):
        args = [target, flag, signed, digest]
        assert not call("record(address,bool,int256,bytes32)", args, b"\x00").is_error
        expected = keccak(b"record(bool,int256,bytes32)")[:4] + b"".join(n.to_bytes(32, "big") for n in args[1:])
        assert seen == [(False, 0, expected)]
    assert call("record(address,bool,int256,bytes32)", [target, 2, 0, digest], b"\x00").is_error
    assert seen == []
    # Return the amount at calldata offset 36. The caller sees the exact ABI request.
    assert not call("refresh(address,uint256)", [target, 19], bytes.fromhex("6024355f5260205ff3")).is_error
    assert state.get_storage(account, 0) == 19
    assert seen == [(True, 0, keccak(b"quote(address,uint256)")[:4] + sender.rjust(32, b"\0") + (19).to_bytes(32, "big"))]
    for length in [0, 31, 33]:
        assert call("refresh(address,uint256)", [target, 32], bytes([0x60,length,0x5f,0xf3])).is_error
    assert state.get_storage(account, 0) == 19

    for method, values in (("enabled", [0, 1]), ("delta", [1 << 255, (1 << 256) - 1]),
                           ("digest", [(1 << 255) + 9, (1 << 256) - 1])):
        for value in values:
            response = b"\x7f" + value.to_bytes(32, "big") + bytes.fromhex("5f5260205ff3")
            assert not call(f"{method}(address)", [target], response).is_error
            assert seen == [(True, 0, keccak(f"{method}()".encode())[:4])]
            assert state.get_storage(account, 0) == value
        for length in (0, 31, 33):
            assert call(f"{method}(address)", [target], bytes([0x60, length, 0x5f, 0xf3])).is_error
            assert state.get_storage(account, 0) == values[-1]
    for dirty in (2, 1 << 255):
        response = b"\x7f" + dirty.to_bytes(32, "big") + bytes.fromhex("5f5260205ff3")
        assert call("enabled(address)", [target], response).is_error
        assert state.get_storage(account, 0) == (1 << 256) - 1

    # A canonical address is accepted, and addresses with nonzero high padding revert.
    result = call("forward(address,uint256)", [target, 37], bytes.fromhex("60ab5f5260205ff3"))
    assert not result.is_error
    assert seen == [(False, 0, keccak(b"route(uint256)")[:4] + (37).to_bytes(32,"big"))]
    assert result.get_log_entries()[0][1][-1] == 0xab
    assert call("forward(address,uint256)", [target, 37], bytes.fromhex("600160a01b5f5260205ff3")).is_error
    assert not call("acknowledge(address)", [target], b"\x00").is_error
    assert seen == [(False, 0, keccak(b"ack()")[:4])]
    assert call("acknowledge(address)", [target], bytes.fromhex("60015ff3")).is_error
    assert call("acknowledge(address)", [target], bytes.fromhex("60ab5f5360015ffd")).output == b"\xab"

    for size in (4096, 4097):
        # The child reverts with an exact-length reason. Only a bounded reason is bubbled.
        code = b"\x61" + size.to_bytes(2,"big") + bytes.fromhex("5ffd")
        for sig,args,static in (("acknowledge(address)",[target],False),
                                ("refresh(address,uint256)",[target,12],True)):
            result = call(sig,args,code)
            child, = result.children
            assert child.is_error and child.msg.is_static == static and len(child.output) == size
            assert result.is_error and result.output == (bytes(size) if size == 4096 else b"")


def check_raw_replies(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    target = (0xcafe).to_bytes(20, "big")
    state.set_balance(account, 6)

    def run(signature, args, child_code):
        data = keccak(signature.encode())[:4] + target.rjust(32,b"\0") + args
        state.set_code(target, child_code)
        result = vm.apply_message(state, Message(500_000,account,sender,0,data,runtime),tx)
        assert not result.is_error
        return state.get_storage(account,0)

    assert run("request(address)", b"", bytes.fromhex("602a5f5260205ff3")) == 42
    assert run("request(address)", b"", bytes.fromhex("602a5f5360015ff3")) == 1
    assert run("request(address)", b"", bytes.fromhex("602a5f5360015ffd")) == 0
    assert run("pay(address,uint256)", (4).to_bytes(32,"big"), bytes.fromhex("60035ffd")) == 3
    assert state.get_balance(account) == 6
    assert run("pay(address,uint256)", (9).to_bytes(32,"big"), b"\x00") == 0
    assert state.get_balance(target) == 0
    assert run("pay(address,uint256)", (4).to_bytes(32,"big"), b"\x00") == 1
    assert state.get_balance(target) == 4

    assert artifact["manifest"]["maxReplyBytes"] == 4096
    for size in (4095, 4096, 4097):
        for reject in (False, True):
            state.set_storage(account,0,77)
            state.set_storage(target,0,0)
            state.set_balance(account,6)
            state.set_balance(target,0)
            # Store and log in the child before returning the requested byte count.
            code = bytes.fromhex("60635f555f5fa061") + size.to_bytes(2,"big") + bytes([0x5f,0xfd if reject else 0xf3])
            state.set_code(target,code)
            data = keccak(b"pay(address,uint256)")[:4] + target.rjust(32,b"\0") + (1).to_bytes(32,"big")
            result = vm.apply_message(state,Message(1_000_000,account,sender,0,data,runtime),tx)
            child, = result.children
            assert child.is_error == reject and len(child.output) == size
            assert result.is_error == (size > 4096) and result.output == b""
            committed = size <= 4096 and not reject
            expected = 77 if size > 4096 else (size if reject else 1)
            assert state.get_storage(account,0) == expected
            assert state.get_storage(target,0) == (99 if committed else 0)
            assert state.get_balance(target) == int(committed) and state.get_balance(account) == 6 - int(committed)
            assert len(result.get_log_entries()) == int(committed)


def check_branch_raw_replies(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    target = (0xcafe).to_bytes(20, "big")

    target_word = int.from_bytes(target,"big")
    other = (0xd00d).to_bytes(20,"big")
    def invoke(signature,*args):
        data = keccak(signature.encode())[:4] + b"".join(x.to_bytes(32,"big") for x in args)
        return vm.apply_message(state,Message(1_000_000,account,sender,0,data,runtime),tx)

    def callback(response):
        save = (b"\x63"+keccak(b"save(uint256)")[:4]+bytes.fromhex("60e01b5f52605a600452"))
        issue = bytes.fromhex("5f5f60245f5f")+b"\x73"+account+bytes.fromhex("5af150")
        return save+issue+response

    def reset(code):
        state.set_storage(account,0,10)
        state.set_balance(account,12)
        state.set_balance(target,0)
        state.set_code(target,code)

    selected = "choose(bool,address,uint256)"
    # The same four bytes mean a malformed but successful U256 response or a caught revert.
    for code,expected,balances in [(bytes.fromhex("63deadbeef5f526004601cf3"),91,(10,2)),
                                   (bytes.fromhex("63deadbeef5f526004601cfd"),14,(12,0)),
                                   (bytes.fromhex("602a5f5260205ff3"),132,(10,2))]:
        reset(callback(code))
        frame = invoke(selected,1,target_word,2)
        assert not frame.is_error and len(frame.children) == 1
        assert frame.children[0].msg.data_as_bytes == keccak(b"read()")[:4] and frame.children[0].msg.value == 2
        assert not frame.children[0].children[0].is_error
        assert state.get_storage(account,0) == expected
        assert (state.get_balance(account),state.get_balance(target)) == balances

    reset(bytes.fromhex("60035ff3"))
    transfer = invoke(selected,0,target_word,3)
    assert not transfer.is_error and transfer.children[0].msg.data_as_bytes == b""
    assert state.get_storage(account,0) == 3 and state.get_balance(target) == 3
    unaffordable = invoke(selected,0,target_word,99)
    assert not unaffordable.is_error and not unaffordable.children and state.get_storage(account,0) == 0

    single = "optional(bool,address)"
    reset(bytes.fromhex("60045ffd"))
    caught = invoke(single,1,target_word)
    assert not caught.is_error and caught.children[0].is_error and state.get_storage(account,0) == 5
    dry = invoke(single,0,target_word)
    assert not dry.is_error and not dry.children and state.get_storage(account,0) == 1

    reset(callback(bytes.fromhex("60025ff3")))
    state.set_code(other,bytes.fromhex("63feedface5f526004601cfd"))
    refused = invoke("raw_then_send(bool,address,address)",1,target_word,int.from_bytes(other,"big"))
    assert refused.is_error and refused.output == bytes.fromhex("feedface")
    assert len(refused.children)==2 and not refused.children[0].is_error and refused.children[1].is_error
    assert state.get_storage(account,0)==10 and state.get_balance(account)==12
    assert state.get_balance(target)==0 and state.get_balance(other)==0


    from eth_abi import encode
    for n in (0,1,31,32,33,97):
        info = bytes(range(n))
        data = keccak(b"blob(bool,address,bytes)")[:4] + encode(["bool","address","bytes"], [True,target,info])
        state.set_code(target,bytes.fromhex("60035ff3"))
        result = vm.apply_message(state,Message(1_000_000,account,sender,0,data,runtime),tx)
        assert not result.is_error and state.get_storage(account,0) == 3
        assert result.children[0].msg.data_as_bytes == keccak(b"record(bytes)")[:4] + encode(["bytes"],[info])
    state.set_code(target,bytes.fromhex("60435f5260205ffd"))
    rejected = vm.apply_message(state,Message(1_000_000,account,sender,0,data,runtime),tx)
    assert not rejected.is_error and rejected.children[0].is_error and state.get_storage(account,0) == 67


def check_reply_helpers(artifact):
    check_raw_replies(artifact)
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    target = (0xcafe).to_bytes(20, "big")
    data = keccak(b"record(address)")[:4] + target.rjust(32, b"\0")
    for code in ("602a5f5260205ff3", "60ff5f5360015ff3", "60035ffd"):
        state.set_code(target, bytes.fromhex(code))
        state.set_storage(account, 0, 0)
        result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)
        assert not result.is_error and state.get_storage(account, 0) == 42

    inspect = keccak(b"inspect(address)")[:4] + target.rjust(32, b"\0")
    request = keccak(b"request(address)")[:4] + target.rjust(32, b"\0")
    for length in (0, 1, 31, 32, 33, 64, 255):
        for word in (0, 1, (1 << 255) + 19, (1 << 256) - 1):
            for reverted in (False, True):
                # Same payload on the success and failure paths, including
                # well-formed words whose value equals either fallback.
                state.set_code(target, b"\x7f" + word.to_bytes(32, "big") + bytes.fromhex("5f5260") +
                               bytes([length, 0x5f, 0xfd if reverted else 0xf3]))
                expected = 0 if reverted else (2 if length == 32 else 1)
                decoded = 0 if reverted else (word if length == 32 else 1)
                for call, value in ((inspect, expected), (request, decoded)):
                    frame = vm.apply_message(state, Message(500_000, account, sender, 0, call, runtime), tx)
                    assert not frame.is_error and len(frame.children) == 1
                    assert frame.children[0].is_error == reverted
                    assert state.get_storage(account, 0) == value


    for call_arm in (0,1):
        for code,expected in [(bytes.fromhex("602a5f5260205ff3"),42 if call_arm else 1),
                              (bytes.fromhex("60045ff3"),1),
                              (bytes.fromhex("60045ffd"),0 if call_arm else 4)]:
            state.set_code(target,code)
            request = keccak(b"choose(bool,address)")[:4] + call_arm.to_bytes(32,"big") + target.rjust(32,b"\0")
            frame = vm.apply_message(state,Message(500_000,account,sender,0,request,runtime),tx)
            assert not frame.is_error and len(frame.children) == 1
            assert frame.children[0].msg.data_as_bytes == (keccak(b"read()")[:4] if call_arm else b"")
            assert state.get_storage(account,0) == expected


def invalid_reply_helpers(source):
    for before, after in (
        ("        value: U256 <- classify(reply)", "        value: U256 <- decode(reply)"),
        ("        value: U256 <- classify(reply)", "        value: U256 <- classify(target)"),

        ("  match response:\n    case Good{data}:\n      match Bytes.decode_word(data):\n"
         "        case Some{x}: x\n        case None{}: U256.one()\n    case Bad{reason}: U256.zero()", "  U256.zero()"),
        ("    case Bad{reason}: U256.zero()\n", ""),
        ("case Bad{reason}: U256.zero()", "case Good{reason}: U256.zero()"),
        ("Bytes.decode_word(data)", "Bytes.decode_word(reason)"),
        ("case Some{x}: x", "case Some{x}: missing"),
        ("case Some{x}: x", "case None{}: U256.zero()"),
        ("        case None{}: U256.one()\n", ""),
        ("case Some{word}: 2", "case Some{word}: 3"),  # violates status_uses_maybe
        ("value: U256 <- decode(reply)", "value: U256 <- decode(reply, reply)"),
        ("value: U256 <- decode(reply)", "value: U256 <- decode(reply)\n      twice: U256 <- decode(reply)"),
        ("value: U256 <- decode(reply)", "value: U256 <- decode(target)"),
        ("def decode(response: Reply)", "@spec\ndef decode(response: Reply)"),
        ("Bytes.length(reason)", "U256.one()"),  # violates the quantified classification law
    ):
        assert before in source
        yield source.replace(before, after, 1)


def check_flash_loan(artifact):
    state, lender, sender, tx, vm, runtime = deploy_cancun(artifact)
    borrower = (0xcafe).to_bytes(20, "big")
    state.set_balance(lender, 50)
    observations = []

    class Observer(vm):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to == borrower:
                observations.append((state.get_balance(lender), state.get_transient_storage(lender, 0)))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    def loan(callback):
        state.set_code(borrower, callback)
        data = keccak(b"loan(address,uint256)")[:4] + borrower.rjust(32,b"\0") + (7).to_bytes(32,"big")
        return Observer.apply_message(state, Message(1_000_000,lender,sender,0,data,runtime),tx)

    repay = (b"\x63" + keccak(b"repay()")[:4] + bytes.fromhex("60e01b5f525f5f60045f34")
             + b"\x73" + lender + bytes.fromhex("5af100"))
    assert not loan(repay).is_error
    assert observations == [(43, b"\x01")]
    assert state.get_balance(lender) == 50 and int.from_bytes(state.get_transient_storage(lender,0),"big") == 0
    unpaid = loan(b"\x00")
    assert unpaid.is_error and unpaid.output == (keccak(b"Underpaid(uint256,uint256)")[:4]
                                                + (50).to_bytes(32,"big") + (43).to_bytes(32,"big"))
    assert state.get_balance(lender) == 50 and state.get_balance(borrower) == 0
    assert int.from_bytes(state.get_transient_storage(lender,0),"big") == 0
    state.set_transient_storage(lender,0,b"\x01")
    observations.clear()
    locked = loan(b"\x00")
    assert locked.is_error and locked.output == keccak(b"Locked()")[:4] and not observations


def check_solc_layout(artifact, declarations, *, bytecode=False):
    compiler = os.environ.get("TENET_SOLC")
    if not compiler:
        return
    name = artifact["contractName"]
    source = f"// SPDX-License-Identifier: MIT\npragma solidity 0.8.30; contract {name} {{ {declarations} }}"
    outputs = ["storageLayout", "transientStorageLayout"]
    if bytecode:
        outputs += ["evm.bytecode.object", "evm.deployedBytecode.object"]
    query = {
        "language": "Solidity",
        "sources": {"layout.sol": {"content": source}},
        "settings": {"evmVersion": "cancun", "outputSelection": {"*": {"*": outputs}}},
    }
    with tempfile.TemporaryFile(mode="w+") as stream:
        subprocess.run([compiler, "--standard-json"], input=json.dumps(query), text=True, stdout=stream, check=True)
        stream.seek(0)
        output = stream.read()
    reference = json.loads(output[output.index("{"):])["contracts"]["layout.sol"][name]
    for key in ("storageLayout", "transientStorageLayout"):
        if key not in artifact:
            assert not reference[key]["storage"]
            continue
        actual = artifact[key]
        # solc appends a source-specific AST id to internal struct type keys.
        # Compare canonical Solidity names, storage coordinates and nested member types.
        def type_id(value):
            return re.sub(r"(t_struct\([^)]*\))\d+_storage", r"\1_storage", value)

        def member(field):
            return {"label": field["label"], "slot": field["slot"], "offset": field["offset"], "type": type_id(field["type"])}

        assert actual["storage"] == [member(field) for field in reference[key]["storage"]]
        types = {}
        for tag, definition in (reference[key]["types"] or {}).items():
            definition = dict(definition)
            for ref in ("key", "value"):
                if ref in definition:
                    definition[ref] = type_id(definition[ref])
            if "members" in definition:
                definition["members"] = [member(field) for field in definition["members"]]
            types[type_id(tag)] = definition
        assert actual["types"] == types
    if bytecode:
        image = reference["evm"]
        return {"bytecode": "0x" + image["bytecode"]["object"],
                "deployedBytecode": "0x" + image["deployedBytecode"]["object"]}


def check_multiplication(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    maximum = (1 << 256) - 1

    def call(name, a, b, static=False):
        selector = keccak(f"{name}(uint256,uint256)".encode())[:4]
        data = selector + a.to_bytes(32, "big") + b.to_bytes(32, "big")
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)

    opcodes = [runtime[pc] for pc in instructions(runtime)]
    assert opcodes.count(0x02) == 3  # One result MUL per method.
    assert opcodes.count(0x04) == 2  # One overflow bound DIV per checked method.

    cases = [(0, 0), (0, maximum), (maximum, 0), (maximum, 1), (1, maximum),
             (0, 13), (7, 13), (2, 1 << 255), (3, maximum), (1 << 128, 1 << 128)]
    for divisor in (2, 3, 17, (1 << 64) + 7, (1 << 128) - 1):
        limit = maximum // divisor
        cases.extend([(limit, divisor), (limit + 1, divisor), (divisor, limit + 1)])
    panic = bytes.fromhex("4e487b71") + (17).to_bytes(32, "big")
    error = keccak(b"ProductTooLarge(uint256,uint256)")[:4]
    for a, b in cases:
        product = a * b
        wrapped = call("wrapping", a, b, True)
        assert not wrapped.is_error and int.from_bytes(wrapped.output, "big") == product & maximum
        for name in ("checked", "proved"):
            old = state.get_storage(account, 0)
            result = call(name, a, b)
            if product <= maximum:
                assert not result.is_error and state.get_storage(account, 0) == product
            else:
                expected = panic if name == "checked" else error + a.to_bytes(32, "big") + b.to_bytes(32, "big")
                assert result.is_error and result.output == expected
                assert state.get_storage(account, 0) == old


def check_addition(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    maximum = 2**256 - 1

    def increase(delta):
        data = keccak(b"increase(uint256)")[:4] + delta.to_bytes(32, "big")
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)

    for value in (0, maximum):
        assert not increase(value).is_error and state.get_storage(account, 0) == value
    for delta in (1, maximum):
        failed = increase(delta)
        assert failed.is_error and state.get_storage(account, 0) == maximum
        assert failed.output == keccak(b"TooLarge(uint256,uint256)")[:4] + maximum.to_bytes(32, "big") + delta.to_bytes(32, "big")

    for signature in (b"divide(uint256)", b"divide_proved(uint256)"):
        for value, divisor in [(0, 1), (17, 7), (3, maximum), (maximum, 1 << 255),
                               (maximum - 1, 3), (1 << 255, 1 << 255), (maximum, 0)]:
            state.set_storage(account, 0, value)
            data = keccak(signature)[:4] + divisor.to_bytes(32, "big")
            result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)
            if divisor:
                assert not result.is_error and state.get_storage(account, 0) == value // divisor
            else:
                expected = (bytes.fromhex("4e487b71") + (17).to_bytes(32, "big") if signature == b"divide(uint256)"
                            else keccak(b"TooLarge(uint256,uint256)")[:4] + bytes(64))
                assert result.is_error and result.output == expected and state.get_storage(account, 0) == value


def check_conditional_calls(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    peer = (0xcafe).to_bytes(20,"big")
    peer_word = int.from_bytes(peer,"big")
    stage = int.from_bytes(keccak(b"Stage(uint256,uint256)"),"big")
    update = keccak(b"update(uint256)")[:4]
    observations = []

    def event(step, value):
        return (account,(stage,step),value.to_bytes(32,"big"))

    class Observer(vm):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to == peer:
                observations.append((message.data_as_bytes, message.value, state.get_balance(account),
                                     state.get_storage(account,0), list(parent_computation.get_log_entries())))
            return super().apply_computation(state,message,transaction_context,parent_computation)

    def send(signature, *args, static=False):
        payload = keccak(signature.encode())[:4] + b"".join(x.to_bytes(32,"big") for x in args)
        return Observer.apply_message(state,Message(2_000_000,account,sender,0,payload,runtime,is_static=static),tx)

    def callback(new_value, ret, fail):
        # update(new_value) on the router, then return our own reply or revert.
        start = b"\x63"+update+bytes.fromhex("60e01b5f52")+b"\x60"+bytes([new_value])+bytes.fromhex("600452")
        invoke = bytes.fromhex("5f5f60245f5f")+b"\x73"+account+bytes.fromhex("5af150")
        result = bytes.fromhex("63deadbeef5f526004601cfd") if fail else b"\x60"+bytes([ret])+bytes.fromhex("5f5260205ff3")
        return start+invoke+result

    def script(fail_second):
        first = callback(31,5,False)
        second = callback(7,11,fail_second)
        test = bytes.fromhex("600435602814")
        target = len(test)+4+len(second)
        return test+b"\x61"+target.to_bytes(2,"big")+b"\x57"+second+b"\x5b"+first

    def reset(fail_second=False):
        state.set_balance(account,30)
        state.set_balance(peer,0)
        for i,val in enumerate((9,70,91)):
            state.set_storage(account,i,val)
        state.set_code(peer,script(fail_second))
        observations.clear()

    def run(first,second):
        return send("route(bool,bool,address,uint256)",first,second,peer_word,40)

    first = (update+(40).to_bytes(32,"big"),1,29,40,[event(1,40)])
    second = (update+(36).to_bytes(32,"big"),1,28,36,[event(1,40),event(2,36)])
    reset()
    both = run(1,1)
    assert not both.is_error and len(both.children) == 2
    assert all(not child.is_error and not child.children[0].is_error for child in both.children)
    assert observations == [first,second]
    assert list(both.get_log_entries()) == [event(1,40),event(2,36)]
    assert tuple(state.get_storage(account,i) for i in range(3)) == (7,18,28)
    assert state.get_balance(peer) == 2

    reset(True)
    refused = run(1,1)
    assert refused.is_error and refused.output == bytes.fromhex("deadbeef") and not refused.get_log_entries()
    assert len(refused.children) == 2 and not refused.children[0].is_error and refused.children[1].is_error
    assert observations == [first,second]
    assert tuple(state.get_storage(account,i) for i in range(3)) == (9,70,91)
    assert state.get_balance(peer) == 0 and state.get_balance(account) == 30

    for choices,expected,calls in [((0,0),(10,10,30),0),((1,0),(36,36,29),1),((0,1),(7,18,29),1)]:
        reset()
        frame = run(*choices)
        assert not frame.is_error and len(frame.children) == calls
        assert tuple(state.get_storage(account,i) for i in range(3)) == expected

    reset()
    state.set_code(peer,bytes.fromhex("60215f5260205ff3"))
    alt = "alternatives(bool,bool,address,uint256)"
    queried = send(alt,1,1,peer_word,6)
    assert not queried.is_error and len(queried.children) == 1 and queried.children[0].msg.is_static
    assert observations[0][:2] == (keccak(b"inspect(uint256)")[:4]+(6).to_bytes(32,"big"),0)
    assert state.get_storage(account,1) == 33 and state.get_storage(account,2) == 30
    observations.clear()
    paid = send(alt,1,0,peer_word,6)
    assert not paid.is_error and observations[0][:3] == (b"",6,24)
    assert state.get_storage(account,2) == 24
    observations.clear()
    dry = send(alt,0,1,peer_word,12)
    assert not dry.is_error and not observations and state.get_storage(account,0) == 12
    frozen = send(alt,1,1,peer_word,5,static=True)
    assert frozen.is_error and len(frozen.children) == 1 and not frozen.children[0].is_error


    # The prefix and suffix are outside the branch. The true arm calls twice.
    for enabled in (0,1):
        reset()
        state.set_code(peer,bytes.fromhex("60215f5260205ff3"))
        frame = send("chain(bool,address)",enabled,peer_word)
        assert not frame.is_error and len(frame.children) == (4 if enabled else 2)
        assert [child.msg.value for child in frame.children] == ([1,1,0,1] if enabled else [1,1])
        assert state.get_storage(account,1) == (33 if enabled else 0)
        assert state.get_storage(account,2) == 28 - enabled


    reset()
    bounded = "bounded(bool,uint256)"
    checked = send(bounded,1,5)
    assert not checked.is_error and tuple(state.get_storage(account,k) for k in range(2)) == (4,4)
    rejected = send(bounded,1,6)
    short = keccak(b"Short(uint256,uint256)")[:4]
    assert rejected.is_error and rejected.output == short + (4).to_bytes(32,"big") + (6).to_bytes(32,"big")
    assert tuple(state.get_storage(account,k) for k in range(2)) == (4,4)
    normal = send(bounded,0,3)
    assert not normal.is_error and state.get_storage(account,1) == 7
    maximum = 2**256 - 1
    overflow = send(bounded,0,maximum)
    assert overflow.is_error and overflow.output == bytes.fromhex("4e487b71")+(17).to_bytes(32,"big")
    assert tuple(state.get_storage(account,k) for k in range(2)) == (7,7)

    for outer,inner,expected in [(1,1,(3,70)),(1,0,(9,3)),(0,1,(4,70))]:
        reset()
        frame = send("once(bool,bool,uint256,uint256)",outer,inner,4,7)
        assert not frame.is_error and tuple(state.get_storage(account,k) for k in range(2)) == expected

    combine = "combine(bool,uint256,uint256)"
    for on,value in [(1,12),(0,7)]:
        assert not send(combine,on,3,4).is_error and state.get_storage(account,1) == value
        overflow = send(combine,on,maximum,2)
        assert overflow.is_error and overflow.output == short + maximum.to_bytes(32,"big")+(2).to_bytes(32,"big")
        assert state.get_storage(account,1) == value

    # The bound is constructed after the external recipient changes storage.
    protected = "protected(bool,address,uint256)"
    reset()
    state.set_code(peer,callback(31,5,False))
    successful = send(protected,1,peer_word,12)
    assert not successful.is_error and not successful.children[0].children[0].is_error
    assert tuple(state.get_storage(account,k) for k in range(2)) == (31,19)
    assert state.get_balance(account) == 29 and state.get_balance(peer) == 1
    reset()
    state.set_code(peer,callback(31,5,False))
    rejected = send(protected,1,peer_word,32)
    assert rejected.is_error and not rejected.children[0].children[0].is_error
    assert rejected.output == short+(31).to_bytes(32,"big")+(32).to_bytes(32,"big")
    assert tuple(state.get_storage(account,k) for k in range(2)) == (9,70)
    assert state.get_balance(account) == 30 and state.get_balance(peer) == 0
    dry = send(protected,0,peer_word,32)
    assert not dry.is_error and not dry.children and state.get_storage(account,1) == 32


    check_only = "check_only(bool,uint256,uint256)"
    previous = tuple(state.get_storage(account,i) for i in range(3))
    assert not send(check_only,1,3,8,static=True).is_error
    assert not send(check_only,0,3,8,static=True).is_error
    order_error = send(check_only,1,8,3,static=True)
    assert order_error.is_error and order_error.output == short+(3).to_bytes(32,"big")+(8).to_bytes(32,"big")
    sum_error = send(check_only,0,maximum,1,static=True)
    assert sum_error.is_error and sum_error.output == bytes.fromhex("4e487b71")+(17).to_bytes(32,"big")
    assert tuple(state.get_storage(account,i) for i in range(3)) == previous

def check_conditional_writes(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    maximum=2**256-1

    def call(signature, *args, fail=False, static=False):
        data = keccak(signature.encode())[:4] + b"".join(n.to_bytes(32, "big") for n in args)
        frame = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)
        assert frame.is_error == fail, signature
        return tuple(state.get_storage(account, key) for key in range(4))

    assert call("route(bool,uint256)", 1, 7) == (7, 0, 7, 0)
    assert call("route(bool,uint256)", 0, 9) == (7, 9, maximum-1, 0)
    assert call("compare(uint256,uint256)", 2, 11) == (2, 2, 4, 1)
    assert call("nested(bool,bool,uint256)", 1, 1, 13) == (13, 2, 13, 1)
    assert call("nested(bool,bool,uint256)", 1, 0, 17) == (13, 17, 13, 1)
    assert call("compare(uint256,uint256)", 8, 3) == (8, 3, 11, 0)
    assert call("nested(bool,bool,uint256)", 0, 1, 19) == (8, 3, 38, 0)
    assert call("nested(bool,bool,uint256)", 1, 1, 5) == (5, 3, 43, 0)
    assert call("nested(bool,bool,uint256)", 1, 0, 6) == (5, 6, 49, 0)
    current = call("compare(uint256,uint256)", 4, 4)
    assert current == (4, 4, 8, 0)
    assert call("assign(bool,uint256)", 1, 12) == (12, 4, 8, 0)
    current = call("assign(bool,uint256)", 0, 17)
    assert current == (12, 17, 8, 0)
    assert call("same(bool,uint256)", 1, 12) == current
    current = call("same(bool,uint256)", 0, 33)
    assert current == (33, 17, 8, 0)
    assert call("route(bool,uint256)", 2, 99, fail=True) == current
    assert call("route(bool,uint256)", 1, 99, static=True, fail=True) == current

    topic = int.from_bytes(keccak(b"Noted(address,bool,uint256)"), "big")
    who = (1 << 159) + 23

    def announce(on, extra, value, expected, *, static=False):
        args = [on, extra, who, value]
        payload = keccak(b"announce(bool,bool,address,uint256)")[:4] + b"".join(v.to_bytes(32,"big") for v in args)
        frame = vm.apply_message(state, Message(500_000, account, sender, 0, payload, runtime, is_static=static), tx)
        assert frame.is_error == static
        assert list(frame.get_log_entries()) == [
            (account, (topic, who, flag), amount.to_bytes(32,"big")) for flag, amount in expected
        ]
        return tuple(state.get_storage(account, key) for key in range(4))

    assert announce(1, 0, 41, [(0,8), (1,41), (0,42), (1,41)]) == (33,17,41,0)
    assert announce(0, 1, 27, [(0,41), (1,27), (0,41)]) == (33,17,41,0)
    assert announce(0, 0, 12, [(0,41), (0,41)]) == (33,12,41,0)
    assert announce(1, 1, 90, [], static=True) == (33,12,41,0)

    recipient = (0xcafe).to_bytes(20, "big")
    address = int.from_bytes(recipient, "big")
    state.set_balance(account, 25)
    observed = []

    class Observer(vm):
        @classmethod
        def apply_computation(cls, state, message, transaction_context, parent_computation=None):
            if message.to == recipient:
                prior_logs = list(parent_computation.get_log_entries())
                observed.append((message.value, bytes(message.data), state.get_balance(account),
                                 state.get_storage(account, 2), prior_logs))
            return super().apply_computation(state, message, transaction_context, parent_computation)

    def transfer(signature, *args, static=False):
        payload = keccak(signature.encode())[:4] + b"".join(x.to_bytes(32, "big") for x in args)
        return Observer.apply_message(state, Message(1_000_000, account, sender, 0, payload, runtime, is_static=static), tx)

    def event(flag, value):
        return (account, (topic, address, flag), value.to_bytes(32, "big"))

    selected = "pay_if(bool,address,uint256)"
    nested = "pay_else(bool,bool,address,uint256)"
    dry = transfer(selected, 0, address, 17)
    assert not dry.is_error and not dry.children and not observed
    assert list(dry.get_log_entries()) == [event(0, 17)] and state.get_balance(account) == 25
    paid = transfer(selected, 1, address, 7)
    assert not paid.is_error and len(paid.children) == 1
    assert observed == [(7, b"", 18, 7, [event(1, 7)])]
    assert list(paid.get_log_entries()) == [event(1, 7)] and state.get_balance(recipient) == 7

    state.set_code(recipient, bytes.fromhex("63deadbeef5f526004601cfd"))
    observed.clear()
    failed = transfer(selected, 1, address, 3)
    assert failed.is_error and failed.output == bytes.fromhex("deadbeef")
    assert observed == [(3, b"", 15, 3, [event(1, 3)])] and not failed.get_log_entries()
    assert state.get_storage(account, 2) == 7 and state.get_balance(account) == 18
    assert state.get_balance(recipient) == 7
    state.set_code(recipient, b"\x00")
    observed.clear()
    # A successful recipient calls back into the router. No pre-call snapshot
    # may overwrite the callback's write after the transfer returns.
    callback_data = keccak(b"assign(bool,uint256)")[:4] + (1).to_bytes(32, "big") + (81).to_bytes(32, "big")
    relay = bytes.fromhex("5f5f60445f5f") + b"\x73" + account + bytes.fromhex("5af15000")
    copy_calldata = b"\x60\x44\x60" + bytes([6 + len(relay)]) + b"\x5f\x39"
    state.set_code(recipient, copy_calldata + relay + callback_data)
    reentered = transfer(selected, 1, address, 0)
    assert not reentered.is_error and len(reentered.children[0].children) == 1
    assert not reentered.children[0].children[0].is_error and state.get_storage(account, 0) == 81
    assert observed == [(0, b"", 18, 0, [event(1, 0)])]
    state.set_code(recipient, b"\x00")
    observed.clear()
    # Only the nested else path issues a call. A mutation-free zero-value call is static-safe.
    assert not transfer(nested, 1, 0, address, 9).is_error and not observed
    assert not transfer(nested, 0, 1, address, 8).is_error and not observed
    static_call = transfer(nested, 0, 0, address, 0, static=True)
    assert not static_call.is_error and observed == [(0, b"", 18, 0, [])]
    observed.clear()
    assert transfer(nested, 0, 0, address, 1, static=True).is_error and not observed
    assert transfer(nested, 0, 1, address, 0, static=True).is_error and not observed
    assert transfer(selected, 1, address, 0, static=True).is_error and not observed
    assert transfer(selected, 0, address, 0, static=True).is_error and not observed


    settle = "settle(bool,address,uint256)"
    state.set_code(recipient, copy_calldata + relay + callback_data)
    observed.clear()
    before_right = state.get_storage(account, 1)
    completed = transfer(settle, 1, address, 4)
    assert not completed.is_error and not completed.children[0].children[0].is_error
    assert observed == [(4, b"", 14, 0, [event(1, 4)])]
    assert state.get_storage(account, 0) == 81 and state.get_storage(account, 2) == 81 + before_right
    assert list(completed.get_log_entries()) == [event(1, 4), event(0, 81 + before_right)]
    observed.clear()
    skipped = transfer(settle, 0, address, 6)
    assert not skipped.is_error and not skipped.children and not observed
    assert state.get_storage(account, 2) == 87 and list(skipped.get_log_entries()) == [event(0, 87)]
    state.set_code(recipient, bytes.fromhex("63deadbeef5f526004601cfd"))
    refused = transfer(settle, 1, address, 2)
    assert refused.is_error and refused.output == bytes.fromhex("deadbeef") and not refused.get_log_entries()
    assert state.get_storage(account, 0) == 81 and state.get_storage(account, 2) == 87


    budgeted = "guarded(bool,address,uint256,uint256)"
    observed.clear()
    refused = transfer(budgeted, 1, address, 12, 8)
    assert refused.is_error and not refused.children and not observed
    assert refused.output == keccak(b"TooMuch(uint256,uint256)")[:4] + (8).to_bytes(32,"big") + (12).to_bytes(32,"big")
    state.set_code(recipient, copy_calldata + relay + callback_data)
    guarded = transfer(budgeted, 1, address, 3, 9)
    assert not guarded.is_error and not guarded.children[0].children[0].is_error
    assert state.get_storage(account, 1) == 6 and state.get_storage(account, 2) == 87
    assert state.get_balance(account) == 11
    state.set_code(recipient, b"\x00")
    observed.clear()
    balance = "liquid(bool,address,uint256)"
    assert not transfer(balance, 1, address, 2).is_error and state.get_storage(account, 2) == 9
    assert not transfer(balance, 0, address, 5).is_error and state.get_storage(account, 2) == 9
    observed.clear()
    frozen = transfer(balance, 1, address, 0, static=True)
    assert frozen.is_error and len(frozen.children) == 1 and len(observed) == 1
    assert state.get_storage(account, 2) == 9


    quote = "quote_if(bool,address,uint256)"
    notify = "notify_if(bool,address,uint256)"
    owner = "owner_if(bool,address,uint256)"
    def encoded(signature, x):
        return keccak(signature.encode())[:4] + x.to_bytes(32,"big")

    state.set_code(recipient, bytes.fromhex("60295f5260205ff3"))
    observed.clear()
    quoted = transfer(quote, 1, address, 7)
    assert not quoted.is_error and quoted.children[0].msg.is_static
    assert observed[0][1] == encoded("quote(uint256)", 7)
    assert state.get_storage(account, 1) == 41 and state.get_storage(account, 2) == 122
    observed.clear()
    assert not transfer(quote, 0, address, 3).is_error and not observed
    assert state.get_storage(account, 2) == 84
    state.set_code(recipient, b"\x00")
    malformed = transfer(quote, 1, address, 6)
    assert malformed.is_error and state.get_storage(account, 2) == 84
    state.set_code(recipient, copy_calldata + relay + callback_data)
    assert not transfer(notify, 1, address, 19).is_error and state.get_storage(account, 0) == 19
    observed.clear()
    notified = transfer(notify, 0, address, 14)
    assert not notified.is_error and not notified.children[0].children[0].is_error
    assert not notified.children[0].msg.is_static and observed[0][1] == encoded("notify(uint256)", 14)
    assert state.get_storage(account, 2) == 81
    assert not transfer(notify, 1, address, 9).is_error and state.get_storage(account, 2) == 9
    state.set_code(recipient, bytes.fromhex("6137895f5260205ff3"))
    observed.clear()
    owned = transfer(owner, 1, address, 2)
    assert not owned.is_error and observed[0][:2] == (2, encoded("settle(uint256)", 2))
    assert list(owned.get_log_entries()) == [(account,(topic,0x3789,1),(2).to_bytes(32,"big"))]
    # A 256-bit result with nonzero address padding is rejected after its call.
    state.set_code(recipient, bytes.fromhex("600160a01b5f5260205ff3"))
    rejected = transfer(owner, 1, address, 1)
    assert rejected.is_error and not rejected.get_log_entries()
    assert state.get_balance(account) == 7

    def respond(value):
        state.set_code(recipient, b"\x7f" + value.to_bytes(32, "big") + bytes.fromhex("5f5260205ff3"))

    for flag in (0, 1, 2):
        respond(flag)
        frame = transfer("flag_if(bool,address)", 1, address)
        assert frame.is_error == (flag == 2)
        assert state.get_storage(account, 3) == min(flag, 1)
    high = (1 << 255) + 0x123456
    for signature, foreign in [("delta_if(bool,address)", "delta()"), ("digest_if(bool,address)", "digest()")]:
        respond(high)
        frame = transfer(signature, 1, address)
        assert not frame.is_error and frame.children[0].msg.data == keccak(foreign.encode())[:4]
        assert state.get_storage(account, 2) == high
        dry = transfer(signature, 0, address)
        assert not dry.is_error and not dry.children and state.get_storage(account, 2) == 0

    from eth_abi import encode
    signature = keccak(b"render_if(bool,address,bytes)")[:4]
    input_bytes = bytes(range(65))
    def render(on, reply):
        code = b"\x61" + len(reply).to_bytes(2,"big") + bytes.fromhex("80600a5f395ff3") + reply
        state.set_code(recipient, code)
        data = signature + encode(["bool","address","bytes"],[on,recipient,input_bytes])
        return Observer.apply_message(state, Message(1_000_000, account, sender, 0, data, runtime), tx)

    for size in (0,1,31,32,33,97):
        reply = encode(["bytes"], [bytes(range(size))])
        frame = render(True, reply)
        expected = keccak(b"render(uint256,bytes)")[:4] + encode(["uint256","bytes"],[9,input_bytes])
        assert not frame.is_error and frame.children[0].msg.data_as_bytes == expected
        assert state.get_storage(account, 1) == size and state.get_storage(account, 2) == size
    bad = encode(["bytes"], [b"x"])
    for invalid in (b"", bad[:-1], bad[:-1] + b"\x01", bytes(32) + bad[32:]):
        rejected = render(True, invalid)
        assert rejected.is_error and state.get_storage(account, 2) == 97
    skipped = render(False, b"")
    assert not skipped.is_error and not skipped.children and state.get_storage(account, 2) == 0

    snapshot = "remember_if(bool,address)"
    state.set_storage(account,0,6)
    state.set_code(recipient,copy_calldata + relay + callback_data)
    taken = transfer(snapshot,1,address)
    assert not taken.is_error and not taken.children[0].children[0].is_error
    assert state.get_storage(account,0) == 81 and state.get_storage(account,2) == 87
    state.set_storage(account,1,42)
    skipped = transfer(snapshot,0,address)
    assert not skipped.is_error and not skipped.children and state.get_storage(account,2) == 42

def check_entry_results(artifact):
    reference = check_solc_layout(artifact, """
        uint256 count; address owner; bool open; bytes32 digest; int256 delta;
        error TooLarge(uint256 prior, uint256 delta);
        function increase(uint256 n) external returns (uint256) {
            uint256 prior = count; count = n;
            if (type(uint256).max - prior < n) revert TooLarge(prior,n);
            return count = prior + n;
        }
        function set_owner(address who) external returns (address) { return owner = who; }
        function set_open(bool on) external returns (bool) { return open = on; }
        function set_digest(bytes32 hash) external returns (bytes32) { return digest = hash; }
        function set_delta(int256 value) external returns (int256) { return delta = value; }
        function relay(address target, uint256 n) external returns (uint256) {
            (bool ok, bytes memory data) = target.call(abi.encodeWithSignature("increase(uint256)",n));
            if (!ok) assembly { revert(add(data,32),mload(data)) }
            return abi.decode(data,(uint256));
        }
    """, bytecode=True)
    expected = {"increase":"uint256", "set_owner":"address", "set_open":"bool", "set_digest":"bytes32", "set_delta":"int256"}
    methods = {entry["name"]:entry for entry in artifact["abi"] if entry["type"] == "function"}
    assert set(methods) == set(expected)
    mask = (1 << 256) - 1
    def word(n):
        return (n & mask).to_bytes(32, "big")
    for name, kind in expected.items():
        assert methods[name]["outputs"] == [{"type":kind,"name":""}]
        assert methods[name]["stateMutability"] == "nonpayable"
    for image in [artifact] + ([reference] if reference else []):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=image is artifact)
        state.set_balance(sender, 10)
        def invoke(name, data, static=False, value=0):
            selector = keccak(f"{name}({expected[name]})".encode())[:4]
            return vm.apply_message(state, Message(500_000, account, sender, value, selector+data, runtime, is_static=static), tx)
        for method, n, slot in [("set_owner", 2**159 + 7, 1), ("set_open", 1, 1),
                                ("set_open", 0, 1), ("set_digest", mask - 41, 2), ("set_delta", -17, 3)]:
            original = state.get_storage(account,slot)
            for invalid in [invoke(method,word(n),True), invoke(method,word(n)[:-1]), invoke(method,word(n),value=1)]:
                assert invalid.is_error and not invalid.output and state.get_storage(account,slot)==original
            result = invoke(method,word(n))
            assert not result.is_error and result.output == word(n)
            stored = n & mask if method != "set_open" else (original & ~(255 << 160)) | n << 160
            assert state.get_storage(account,slot) == stored
        for name, dirty in [("set_owner", 1<<160), ("set_open", 2)]:
            unchanged = state.get_storage(account,1)
            assert invoke(name,word(dirty)).is_error and state.get_storage(account,1)==unchanged
        for n, total in [(6,6), (11,17), (mask-17,mask)]:
            result = invoke("increase",word(n))
            assert not result.is_error and result.output==word(total) and state.get_storage(account,0)==total
        failure = invoke("increase",word(1))
        assert failure.is_error and failure.output == keccak(b"TooLarge(uint256,uint256)")[:4] + word(mask) + word(1)
        assert state.get_storage(account,0)==mask
        if image is artifact and reference:
            forwarder = (0xbeef).to_bytes(20,"big")
            relay = bytes.fromhex(reference["deployedBytecode"][2:])
            state.set_code(forwarder,relay)
            state.set_storage(account,0,0)
            selector = keccak(b"relay(address,uint256)")[:4]
            def forwarded(n):
                payload = selector + word(int.from_bytes(account,"big")) + word(n)
                return vm.apply_message(state, Message(600_000,forwarder,sender,0,payload,relay),tx)
            assert forwarded(23).output == word(23) and state.get_storage(account,0)==23
            refusal = forwarded(mask)
            assert refusal.is_error and refusal.output == keccak(b"TooLarge(uint256,uint256)")[:4] + word(23) + word(mask)
            assert state.get_storage(account,0)==23


def check_entry_bytes(artifact):
    from eth_abi import decode, encode

    reference = check_solc_layout(artifact, """
        uint256 size;
        error TooLong(uint256 size,uint256 limit);
        function remember(bytes calldata data) external returns (bytes memory) {
            size = data.length;
            return data;
        }
        function forward(address peer,bytes calldata data) external returns (bytes memory) {
            (bool ok,bytes memory raw) = peer.call(abi.encodeWithSignature("remember(bytes)",data));
            if (!ok) assembly { revert(add(raw,32),mload(raw)) }
            bytes memory received = abi.decode(raw,(bytes));
            size = received.length;
            return received;
        }
        function bounded(bytes calldata data,uint256 limit) external pure returns (bytes memory) {
            if (data.length>limit) revert TooLong(data.length,limit);
            return data;
        }
    """, bytecode=True)
    abi = {item["name"]:item for item in artifact["abi"] if item["type"]=="function"}
    for name, mutability in [("remember","nonpayable"),("forward","nonpayable"),("bounded","view")]:
        assert abi[name]["outputs"] == [{"type":"bytes","name":""}] and abi[name]["stateMutability"]==mutability
    state, account, sender, tx, vm, code = deploy_cancun(artifact)
    peer = (0xbeef).to_bytes(20,"big")
    solc = (0xcafe).to_bytes(20,"big")
    if reference:
        state.set_code(solc,bytes.fromhex(reference["deployedBytecode"][2:]))
    def invoke(to, sig, payload, static=False):
        return vm.apply_message(state,Message(3_000_000,to,sender,0,keccak(sig.encode())[:4]+payload,
                                              state.get_code(to),is_static=static),tx)
    def blob(data):
        return encode(["bytes"],[data])
    def runtime_return(payload):
        size=len(payload).to_bytes(2,"big")
        return b"\x61"+size+b"\x80\x60\x0a\x5f\x39\x5f\xf3"+payload
    for n in (0,1,31,32,33,63,64,65,256,513):
        data=bytes((i*11)%256 for i in range(n))
        remembered=invoke(account,"remember(bytes)",blob(data))
        assert not remembered.is_error and remembered.output==blob(data) and state.get_storage(account,0)==n
        before=state.get_storage(account,0)
        assert invoke(account,"remember(bytes)",blob(data),True).is_error and state.get_storage(account,0)==before
        for static in (True,False):
            got=invoke(account,"bounded(bytes,uint256)",encode(["bytes","uint256"],[data,n]),static)
            assert not got.is_error and got.output==blob(data)
            if n:
                fail=invoke(account,"bounded(bytes,uint256)",encode(["bytes","uint256"],[data,n-1]),static)
                error=keccak(b"TooLong(uint256,uint256)")[:4]+encode(["uint256","uint256"],[n,n-1])
                assert fail.is_error and fail.output==error and state.get_storage(account,0)==before
        other=data[::-1]+b"reply"
        state.set_code(peer,runtime_return(blob(other)))
        result=invoke(account,"forward(address,bytes)",encode(["address","bytes"],[peer,data]))
        assert not result.is_error and result.output==blob(other) and state.get_storage(account,0)==len(other)
        assert result.children[0].msg.data_as_bytes==keccak(b"remember(bytes)")[:4]+blob(data)
        if reference:
            for origin,target in [(solc,account),(account,solc)]:
                forwarded=invoke(origin,"forward(address,bytes)",encode(["address","bytes"],[target,data]))
                assert not forwarded.is_error and decode(["bytes"],forwarded.output)==(data,)
                assert forwarded.output==blob(data) and state.get_storage(origin,0)==n and state.get_storage(target,0)==n
    clean=blob(b"x")
    for bad in [b"", clean[:-1], bytes(32)+clean[32:],clean[:-1]+b"\x01", clean[:32]+bytes([255])*32+clean[64:]]:
        before=state.get_storage(account,0)
        assert invoke(account,"remember(bytes)",bad).is_error and state.get_storage(account,0)==before
        state.set_code(peer,runtime_return(bad))
        failed=invoke(account,"forward(address,bytes)",encode(["address","bytes"],[peer,b"input"]))
        assert failed.is_error and not failed.output and state.get_storage(account,0)==before


def check_result_view(artifact):
    reference = check_solc_layout(artifact, """
        uint256 budget;
        constructor(uint256 n) { budget = n; }
        error Exceeds(uint256 request,uint256 available);
        function remaining(uint256 n) external view returns (uint256) {
            if (n>budget) revert Exceeds(n,budget);
            return budget-n;
        }
    """, bytecode=True)
    method, = [m for m in artifact["abi"] if m["type"]=="function"]
    assert method["stateMutability"]=="view" and method["outputs"]==[{"type":"uint256","name":""}]
    encode = lambda n: n.to_bytes(32,"big")
    for image in [artifact] + ([reference] if reference else []):
        state, account, sender, tx, vm, code = deploy_cancun(image, encode(31), reject_trailing=image is artifact)
        for static in (True, False):
            for n in (0, 17, 31, 32, 2**256-1):
                data = keccak(b"remaining(uint256)")[:4] + encode(n)
                result = vm.apply_message(state, Message(500_000,account,sender,0,data,code,is_static=static),tx)
                expected = (keccak(b"Exceeds(uint256,uint256)")[:4] + encode(n) + encode(31)) if n>31 else encode(31-n)
                assert result.is_error == (n>31) and result.output == expected and state.get_storage(account,0)==31


def check_nominal_storage(artifact, transient=False):
    declarations = """
        bytes32 observed; int256 signed; bytes32 transient digest; int256 transient delta;
        function capture(bytes32 hash, int256 amount) external {
            bytes32 oldHash = digest; int256 oldDelta = delta;
            digest = hash; delta = amount;
            observed = digest; signed = delta;
            digest = oldHash; delta = oldDelta;
        }
    """ if transient else """
        struct Quote {address owner; bool live; bytes32 digest; int256 delta;}
        bytes32 digest; Quote quote; int256 delta;
        constructor(bytes32 hash, int256 amount, uint256 n) {
            digest = hash; quote.live = true; quote.digest = hash;
            quote.delta = amount; delta = int256(n);
        }
        function replace(bytes32 hash, int256 amount) external {
            digest = quote.digest; quote.digest = hash; delta = quote.delta; quote.delta = amount;
        }
        function choose(bool on, bytes32 hash, int256 amount) external {
            if (on) {quote.digest = hash;} else {quote.delta = amount;}
        }
        function read_digest() external view returns (bytes32) {return quote.digest;}
        function read_delta() external view returns (int256) {return quote.delta;}
        function previous_digest() external view returns (bytes32) {return digest;}
        function previous_delta() external view returns (int256) {return delta;}
        function below(int256 n) external view returns (bool) {return quote.delta < n;}
    """
    reference = check_solc_layout(artifact, declarations, bytecode=True)
    mask = 2**256 - 1
    def encoded(value):
        return (value & mask).to_bytes(32, "big")

    initial = (mask - 13, -3, 2**255 + 7)
    creation = b"" if transient else b"".join(map(encoded, initial))
    for image in [artifact] + ([reference] if reference else []):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, creation, reject_trailing=image is artifact)
        def call(signature, args=(), static=False):
            selector = keccak(signature.encode())[:4]
            data = selector + b"".join(map(encoded, args))
            return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)

        def slots(count):
            return [state.get_storage(account, i) for i in range(count)]

        if transient:
            state.set_transient_storage(account, 0, encoded(initial[0]))
            state.set_transient_storage(account, 1, encoded(initial[1]))
            for digest, amount in [(1, -(2**255)), (mask, -1)]:
                assert call("capture(bytes32,int256)", (digest, amount), True).is_error
                assert not call("capture(bytes32,int256)", (digest, amount)).is_error
                assert slots(2) == [digest, amount & mask]
                assert [state.get_transient_storage(account, i) for i in range(2)] == list(map(encoded, initial[:2]))
            continue

        assert slots(5) == [initial[0], 1 << 160, initial[0], initial[1] & mask, initial[2]]
        neighbor = ((1 << 96) - 1) << 160 | 0x1234
        state.set_storage(account, 1, neighbor)
        old_hash, old_delta = initial[:2]
        for digest, amount in [(1, -(2**255)), (mask, 2**255 - 1)]:
            assert call("replace(bytes32,int256)", (digest, amount), True).is_error
            assert not call("replace(bytes32,int256)", (digest, amount)).is_error
            assert slots(5) == [old_hash, neighbor, digest, amount & mask, old_delta & mask]
            assert call("previous_digest()", static=True).output == encoded(old_hash)
            assert call("previous_delta()", static=True).output == encoded(old_delta)
            assert call("below(int256)", (0,), True).output == encoded(amount < 0)
            assert not call("choose(bool,bytes32,int256)", (1, mask - digest, 7)).is_error
            assert not call("choose(bool,bytes32,int256)", (0, 7, -amount - 1)).is_error
            old_hash, old_delta = mask - digest, -amount - 1
            assert call("read_digest()", static=True).output == encoded(old_hash)
            assert call("read_delta()", static=True).output == encoded(old_delta)
            previous = slots(5)
            assert call("choose(bool,bytes32,int256)", (2, 7, 8)).is_error and slots(5) == previous


def check_records(artifact):
    reference = check_solc_layout(artifact, """
        struct Position { uint256 credits; address owner; bool live; }
        bool enabled; Position current; bool locked; Position previous;
        constructor() { current.live = true; current.credits = 13; }
        function update(address account, bool flag, uint256 amount) external {
            current.owner=account; current.live=flag; current.credits=amount;
        }
        function owner() external view returns(address) { return current.owner; }
        function live() external view returns(bool) { return current.live; }
        function credits() external view returns(uint256) { return current.credits; }
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"] == "record-storage-v1"
    assert [(f["label"], f["slot"]) for f in artifact["storageLayout"]["storage"]] == [
        ("enabled", "0"), ("current", "1"), ("locked", "3"), ("previous", "4")]
    members = artifact["storageLayout"]["types"]["t_struct(Position)_storage"]["members"]
    assert [(m["label"],m["slot"],m["offset"]) for m in members] == [
        ("credits","0",0), ("owner","1",0), ("live","1",20)]

    def observations(image):
        state, address, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=False)
        def call(signature, args=(), static=False):
            data = keccak(signature)[:4] + b"".join(v.to_bytes(32,"big") for v in args)
            return vm.apply_message(state, Message(500_000,address,sender,0,data,runtime,is_static=static),tx)
        assert state.get_storage(address,1) == 13 and state.get_storage(address,2) == 1 << 160
        for key, value in [(0,1), (3,1), (4,2**159+3), (5,31337)]:
            state.set_storage(address,key,value)
        results = []
        for args in [(2**160-1,0,2**255+7),(0,1,0)]:
            assert call(b"update(address,bool,uint256)",args,static=True).is_error
            assert not call(b"update(address,bool,uint256)",args).is_error
            for sig, word in zip([b"owner()",b"live()",b"credits()"],args):
                returned=call(sig,static=True)
                assert not returned.is_error and returned.output==word.to_bytes(32,"big")
            slots=[state.get_storage(address,i) for i in range(6)]
            assert slots == [1,args[2],args[0] | (args[1]<<160),1,2**159+3,31337]
            results.append(slots)
        for args in [(2**160,0,0),(0,2,0)]:
            assert call(b"update(address,bool,uint256)",args).is_error
        return results
    actual=observations(artifact)
    if reference:
        assert observations(reference)==actual


def check_packed_fields(artifact):
    reference = check_solc_layout(artifact, """
        uint256 first; address owner; bool enabled; bool paused; uint256 counter; bool transient active;
        function configure(address who, bool on) external { owner = who; enabled = on; }
        function toggle(bool on) external { paused = on; }
        function pause() external { paused = true; }
        function mark(bool on) external { bool old = active; active = on; counter = active ? 1 : 0; active = old; }
        function set_first(uint256 x) external { first = x; }
        function set_counter(uint256 x) external { counter = x; }
        function owner_address() external view returns (address) { return owner; }
        function enabled_flag() external view returns (bool) { return enabled; }
        function paused_flag() external view returns (bool) { return paused; }
        function running() external view returns (bool) { return !paused && enabled; }
        function active_flag() external view returns (bool) { return active; }
        function first_word() external view returns (uint256) { return first; }
        function count() external view returns (uint256) { return counter; }
    """, bytecode=True)
    worlds = [deploy_cancun(artifact)]
    if reference:
        worlds.append(deploy_cancun(reference, reject_trailing=False))

    full = 2**256 - 1
    address = 2**159 + 0x1234
    encoded = lambda n: n.to_bytes(32, "big")
    for state, account, *_ in worlds:
        assert state.get_storage(account, 1) == 0
        # A noncanonical boolean byte and nonzero neighboring padding must survive
        # an unrelated write, and the getter must interpret any nonzero byte as true.
        state.set_storage(account, 1, full)
        state.set_transient_storage(account, 0, encoded((full ^ 255) | 1))

    def call(signature, args=(), expected=None, *, fail=False):
        results = []
        for state, account, sender, tx, vm, runtime in worlds:
            data = keccak(signature.encode())[:4] + b"".join(encoded(n) for n in args)
            frame = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)
            assert frame.is_error == fail, signature
            assert frame.output == (encoded(expected) if expected is not None else b""), signature
            slots = [state.get_storage(account, n) for n in range(3)]
            transient = int.from_bytes(state.get_transient_storage(account, 0), "big")
            results.append((slots, transient))
        assert all(item == results[0] for item in results), signature
        return results[0]

    call("enabled_flag()", expected=1)
    call("paused_flag()", expected=1)
    call("running()", expected=0)
    call("set_first(uint256)", [77])
    call("set_counter(uint256)", [99])
    slots, transient = call("configure(address,bool)", [address, 0])
    tail = (full >> 168) << 168
    assert slots == [77, tail | address, 99] and transient == (full ^ 255) | 1
    call("owner_address()", expected=address)
    call("enabled_flag()", expected=0)
    slots, _ = call("toggle(bool)", [0])
    assert slots[1] == ((full >> 176) << 176) | address
    call("pause()")
    call("paused_flag()", expected=1)
    slots, transient = call("mark(bool)", [0])
    assert slots[2] == 0 and transient == (full ^ 255) | 1
    call("active_flag()", expected=1)
    slots, transient = call("mark(bool)", [1])
    assert slots[2] == 1 and transient == (full ^ 255) | 1
    call("mark(bool)", [2], fail=True)
    call("configure(address,bool)", [2**160, 1], fail=True)
    call("first_word()", expected=77)
    call("count()", expected=1)


def check_transient(artifact):
    check_solc_layout(artifact, "uint256 transient scratch; uint256 saved;")
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    persistent, = artifact["storageLayout"]["storage"]
    temporary, = artifact["transientStorageLayout"]["storage"]
    assert (persistent["label"], temporary["label"]) == ("saved", "scratch")
    assert persistent["slot"] == temporary["slot"] == "0"
    state.set_transient_storage(account, 0, b"\x2a")
    data = keccak(b"remember(uint256)")[:4] + (57).to_bytes(32, "big")
    success = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)
    assert not success.is_error and state.get_storage(account, 0) == 57
    assert int.from_bytes(state.get_transient_storage(account, 0), "big") == 42
    static = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=True), tx)
    assert static.is_error and int.from_bytes(state.get_transient_storage(account, 0), "big") == 42


def check_register(artifact):
    # Both entry bodies use the checked state transformer. The two getters
    # write their ABI results to memory. The captured old field stays on stack.
    runtime_bytes = bytes.fromhex(artifact["deployedBytecode"][2:])
    ops = [runtime_bytes[pc] for pc in instructions(runtime_bytes)]
    assert ops.count(0x55) == 3
    if artifact["manifest"]["backend"] == "checked-book":
        assert artifact["manifest"]["refinement"] == "trusted-validator"
    else:
        assert ops.count(0x52) == 2 and 0x51 not in ops
        assert artifact["manifest"]["validationScope"] == "payable-word-storage-v2"
    check_solc_layout(artifact, "uint256 value; uint256 previous;")
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    layout = artifact["storageLayout"]["storage"]
    assert [(item["label"], item["slot"], item["offset"]) for item in layout] == [
        ("value", "0", 0), ("previous", "1", 0)]
    constructor, entry, credit, current, previous = artifact["abi"]
    assert constructor == {"type": "constructor", "inputs": [], "stateMutability": "nonpayable"}
    assert entry["name"] == "advance" and entry["stateMutability"] == "nonpayable" and not entry["outputs"]
    assert credit["stateMutability"] == "payable" and credit["inputs"] == []
    assert current["stateMutability"] == previous["stateMutability"] == "view"

    def call(signature, args=(), static=False, value=0):
        data = keccak(signature.encode())[:4] + b"".join(n.to_bytes(32, "big") for n in args)
        return vm.apply_message(state, Message(500_000, account, sender, value, data, runtime, is_static=static), tx)

    old = 0
    for delta in [9, 13, (1 << 256) - 5, 42]:
        assert call("advance(uint256)", [delta], static=True).is_error
        update = call("advance(uint256)", [delta])
        assert not update.is_error and update.output == b"" and not update.get_log_entries()
        new = (old + delta) % (1 << 256)
        for signature, slot, want in [("current()", 0, new), ("last()", 1, old)]:
            read = call(signature, static=True)
            assert not read.is_error and read.output == want.to_bytes(32, "big")
            assert state.get_storage(account, slot) == want
        old = new
    state.set_balance(sender, 100)
    assert call("advance(uint256)", [1], value=5).is_error
    assert call("current()", value=5).is_error
    assert not call("credit()", value=17).is_error
    assert state.get_balance(account) == 17 and state.get_balance(sender) == 83
    assert state.get_storage(account, 0) == (old + 17) % 2**256


def check_state_swap(artifact):
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    def invoke(entry, static=False):
        data = keccak(entry.encode())[:4]
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)
    for a, b in ((19, 7), ((1 << 255) + 5, 0), (42, 42)):
        state.set_storage(account, 0, a)
        state.set_storage(account, 1, b)
        assert invoke("swap()", True).is_error
        assert not invoke("swap()").is_error
        assert (state.get_storage(account, 0), state.get_storage(account, 1)) == (b, a)
        assert invoke("preserve()", True).is_error
        assert not invoke("preserve()").is_error
        assert state.get_storage(account, 0) == b


def check_word_keys(artifact):
    reference = check_solc_layout(artifact, """
        mapping(uint256=>uint256) numbers;
        mapping(bytes32=>uint256) digests;
        mapping(address=>mapping(uint256=>uint256)) accounts;
        mapping(bytes32=>mapping(address=>uint256)) pairs;
        function mark(uint256 i, bytes32 d, address a, uint256 v) external {
            unchecked { numbers[i+1]=v; } digests[d]=v; accounts[a][i]=v; pairs[d][a]=v;
        }
        function total(uint256 i, bytes32 d, address a) external view returns(uint256) {
            unchecked { return numbers[i]+digests[d]+accounts[a][i]+pairs[d][a]; }
        }
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"]=="word-key-mapping-v1"
    maximum = 2**256-1
    def location(key, base):
        return int.from_bytes(keccak(key.to_bytes(32,"big") + base.to_bytes(32,"big")), "big")
    def observe(image):
        state, account, sender, tx, vm, runtime=deploy_cancun(image,reject_trailing=False)
        def call(signature,args,static=False):
            data=keccak(signature)[:4]+b"".join(w.to_bytes(32,"big") for w in args)
            return vm.apply_message(state,Message(800_000,account,sender,0,data,runtime,is_static=static),tx)
        owner=2**159+3
        x,y=2**255+19,2**254+37
        expected={}
        samples=[(x,y,owner,17),(19,37,owner,31),(x,37,owner+1,73),(maximum,maximum,owner,maximum),(x,y,owner,0)]
        snapshots=[]
        for i,d,a,v in samples:
            assert call(b"mark(uint256,bytes32,address,uint256)",(i,d,a,v),True).is_error
            assert not call(b"mark(uint256,bytes32,address,uint256)",(i,d,a,v)).is_error
            for slot in [location((i+1)&maximum,0),location(d,1),location(i,location(a,2)),location(a,location(d,3))]:
                expected[slot]=v
            for slot,word in expected.items():
                assert state.get_storage(account,slot)==word
            returned=[]
            for index,digest,addr,_ in samples:
                slots=[location(index,0),location(digest,1),location(index,location(addr,2)),location(addr,location(digest,3))]
                result=call(b"total(uint256,bytes32,address)",(index,digest,addr),True)
                want=sum(expected.get(s,0) for s in slots)&maximum
                assert not result.is_error and result.output==want.to_bytes(32,"big")
                returned.append(want)
            snapshots.append(returned)
        assert call(b"mark(uint256,bytes32,address,uint256)",(x,y,2**160,1)).is_error
        return snapshots
    actual=observe(artifact)
    if reference: assert observe(reference)==actual


def check_signed_map_keys(artifact):
    reference = check_solc_layout(artifact, """
        mapping(int256=>mapping(bool=>uint256)) numbers;
        mapping(bool=>mapping(int256=>uint256)) flags;
        function put(int256 i,bool b,uint256 v) external {numbers[i][b]=v; flags[b][i]=v;}
        function by_number(int256 i,bool b) external view returns(uint256) {return numbers[i][b];}
        function by_flag(bool b,int256 i) external view returns(uint256) {return flags[b][i];}
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"] == "typed-mapping-keys-v2"
    mask = 2**256-1
    minimum = -(2**255)
    cases = [(minimum+17,0,13), (17,0,29), (minimum+17,1,41), (-1,1,mask),
             (2**255-1,1,7), (0,0,3), (minimum,1,53), (minimum+17,0,0)]
    def location(path, base):
        word = base.to_bytes(32,"big")
        for key in path:
            word = keccak((key & mask).to_bytes(32,"big") + word)
        return int.from_bytes(word,"big")

    def observe(image):
        state,account,sender,tx,vm,runtime=deploy_cancun(image,reject_trailing=False)
        def call(signature,args,static=False):
            data=keccak(signature)[:4]+b"".join((w & mask).to_bytes(32,"big") for w in args)
            return vm.apply_message(state,Message(800_000,account,sender,0,data,runtime,is_static=static),tx)
        expected={}
        snapshots=[]
        for index,flag,value in cases:
            args=[index,flag,value]
            assert call(b"put(int256,bool,uint256)",args,True).is_error
            assert not call(b"put(int256,bool,uint256)",args).is_error
            expected[index,flag]=value
            snapshot=[]
            for i,b,_ in cases:
                want=expected.get((i,b),0)
                for slot,sig,params in [(location((i,b),0),b"by_number(int256,bool)",[i,b]),
                                        (location((b,i),1),b"by_flag(bool,int256)",[b,i])]:
                    assert state.get_storage(account,slot)==want
                    result=call(sig,params,True)
                    assert not result.is_error and result.output==want.to_bytes(32,"big")
                    snapshot.append(want)
            snapshots.append(snapshot)
        for invalid in (2,256,2**255,mask):
            assert call(b"put(int256,bool,uint256)",[minimum,invalid,99]).is_error
            assert call(b"by_number(int256,bool)",[minimum,invalid],True).is_error
            assert call(b"by_flag(bool,int256)",[invalid,minimum],True).is_error
            for slot in (location((minimum,invalid),0),location((invalid,minimum),1)):
                assert state.get_storage(account,slot)==0
        return snapshots

    actual=observe(artifact)
    if reference:
        assert observe(reference)==actual


def check_map_records(artifact):
    reference = check_solc_layout(artifact, """
        struct Position { address owner; bool open; uint256 amount; bytes32 digest; }
        mapping(uint256 => mapping(bytes32 => Position)) books;
        function set_owner(uint256 i, bytes32 t, address a) external { books[i][t].owner=a; }
        function set_open(uint256 i, bytes32 t, bool b) external { books[i][t].open=b; }
        function set_amount(uint256 i, bytes32 t, uint256 n) external { books[i][t].amount=n; }
        function set_digest(uint256 i, bytes32 t, bytes32 h) external { books[i][t].digest=h; }
        function owner(uint256 i, bytes32 t) external view returns(address) { return books[i][t].owner; }
        function is_open(uint256 i, bytes32 t) external view returns(bool) { return books[i][t].open; }
        function amount(uint256 i, bytes32 t) external view returns(uint256) { return books[i][t].amount; }
        function digest(uint256 i, bytes32 t) external view returns(bytes32) { return books[i][t].digest; }
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"] == "record-mapping-values-v1"
    limit = 2**256 - 1
    address_mask = 2**160 - 1
    paths = [(2**255+7,2**254+5), (7,2**254+5), (2**255+7,5)]
    books = []
    for path in paths:
        base = bytes(32)
        for key in path:
            base = keccak(key.to_bytes(32, "big") + base)
        books.append(int.from_bytes(base, "big"))
    fields = [(b"owner",b"owner",b"address"),(b"open",b"is_open",b"bool"),(b"amount",b"amount",b"uint256"),(b"digest",b"digest",b"bytes32")]
    def observe(image):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=False)
        def call(sig, args, static=False):
            data = keccak(sig)[:4] + b"".join(w.to_bytes(32, "big") for w in args)
            return vm.apply_message(state, Message(2_000_000,account,sender,0,data,runtime,is_static=static),tx)
        # Keep dirty high bytes and a noncanonical true. Updating the adjacent
        # address preserves both until that bool itself is overwritten.
        expected = [[(limit ^ (2**168-1)) | (0x80 << 160) | 0x1234,0,0], [0,0,0], [0,0,0]]
        state.set_storage(account,books[0],expected[0][0])
        snapshots = []
        for row, field, value in [(0,0,address_mask),(0,2,limit),(0,3,2**255),(1,1,1),(2,2,19),
                                  (0,1,0),(0,0,0),(0,2,0),(0,3,0),(1,1,0)]:
            member,_,ty = fields[field]
            sig = b"set_"+member+b"(uint256,bytes32,"+ty+b")"
            args = [*paths[row],value]
            assert call(sig,args,True).is_error
            assert not call(sig,args).is_error
            words = expected[row]
            if field == 0: words[0] = (words[0] & ~address_mask) | value
            elif field == 1: words[0] = (words[0] & ~(255<<160)) | (value<<160)
            else: words[field-1] = value
            read = []
            for path,base,raw in zip(paths,books,expected):
                assert [state.get_storage(account,(base+k)&limit) for k in range(3)] == raw
                logical = [raw[0]&address_mask,int(bool((raw[0]>>160)&255)),*raw[1:]]
                for (_,getter,_), want in zip(fields,logical):
                    result=call(getter+b"(uint256,bytes32)",path,True)
                    assert not result.is_error and result.output == want.to_bytes(32,"big")
                    read.append(want)
            snapshots.append(read)
        return snapshots
    actual = observe(artifact)
    if reference:
        assert observe(reference) == actual


def check_map_values(artifact):
    reference = check_solc_layout(artifact, """
        mapping(address=>bool) active;
        mapping(bytes32=>address) owners;
        mapping(uint256=>bytes32) digests;
        mapping(address=>mapping(bytes32=>int256)) deltas;
        function save(address a,bytes32 t,uint256 i,bool on,address o,bytes32 d,int256 n) external {
            active[a]=on; owners[t]=o; digests[i]=d; deltas[a][t]=n;
        }
        function enabled(address a) external view returns(bool) { return active[a]; }
        function owner(bytes32 t) external view returns(address) { return owners[t]; }
        function digest(uint256 i) external view returns(bytes32) { return digests[i]; }
        function delta(address a,bytes32 t) external view returns(int256) { return deltas[a][t]; }
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"] == "typed-mapping-values-v1"
    maximum = 2**256 - 1
    address_mask = 2**160 - 1
    a, t, i = 2**159 + 51, 2**255 + 71, 2**254 + 91
    def location(key, slot):
        return int.from_bytes(keccak(key.to_bytes(32, "big") + slot.to_bytes(32, "big")), "big")
    def observe(image):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=False)
        def call(signature, args, static=False):
            data = keccak(signature)[:4] + b"".join(w.to_bytes(32, "big") for w in args)
            return vm.apply_message(state, Message(1_000_000, account, sender, 0, data, runtime, is_static=static), tx)
        paths = [(a,t,i), (51,71,91)]
        entries = [(location(a0,0), location(t0,1), location(i0,2), location(t0,location(a0,3))) for a0,t0,i0 in paths]
        fields = [(b"enabled(address)",(0,)), (b"owner(bytes32)",(1,)),
                  (b"digest(uint256)",(2,)), (b"delta(address,bytes32)",(0,1))]
        expected = [[(maximum ^ 255) | 0x80,(maximum ^ address_mask) | 43,0,0],[0,0,0,0]]
        for cell, initial in zip(entries[0], expected[0]):
            state.set_storage(account,cell,initial)
        def reads():
            words = []
            for path,cells,stored in zip(paths,entries,expected):
                assert [state.get_storage(account,slot) for slot in cells] == stored
                for (signature,indices), value in zip(fields, [int(bool(stored[0] & 255)),stored[1] & address_mask,*stored[2:]]):
                    actual = call(signature,[path[k] for k in indices],static=True)
                    assert not actual.is_error and actual.output == value.to_bytes(32,"big")
                    words.append(value)
            return words
        snapshots = [reads()]
        for index,on,owner,digest,delta in [(0,1,address_mask,2**255,maximum),(1,1,a,t,2**255),(0,0,0,0,0)]:
            args = [*paths[index],on,owner,digest,delta]
            signature = b"save(address,bytes32,uint256,bool,address,bytes32,int256)"
            assert call(signature,args,static=True).is_error
            assert not call(signature,args).is_error
            old = expected[index]
            expected[index] = [(old[0] & ~255) | on,(old[1] & ~address_mask) | owner,digest,delta]
            snapshots.append(reads())
        args = [a,t,i,1,43,0,0]
        for pos,bad in ((0,2**160),(3,2),(4,2**160)):
            invalid = args.copy()
            invalid[pos] = bad
            assert call(signature,invalid).is_error
        return snapshots
    actual = observe(artifact)
    if reference:
        assert observe(reference) == actual


def check_deep_maps(artifact):
    reference = check_solc_layout(artifact, """
        mapping(address=>mapping(bytes32=>mapping(uint256=>uint256))) ledger;
        function put(address owner,bytes32 tag,uint256 key,uint256 amount) external {
            unchecked { ledger[owner][tag][key+1]=amount; }
        }
        function get(address owner,bytes32 tag,uint256 key) external view returns(uint256) {
            return ledger[owner][tag][key];
        }
    """, bytecode=True)
    assert artifact["manifest"]["validationScope"] == "nested-mapping-storage-v2"
    maximum = 2**256 - 1
    owner, tag, key = 2**159+19, 2**255+29, 2**255+41
    changes = [(owner, tag, key, maximum), (owner, tag, 41, 13),
               (owner, 29, key, 23), (owner+1, tag, key, 37),
               (owner, tag, maximum, 53), (owner, tag, key, 0)]
    paths = [(a, b, (k+1) & maximum) for a, b, k, _ in changes]

    def observe(image):
        state, account, sender, tx, vm, runtime = deploy_cancun(image, reject_trailing=False)
        def call(signature, args, static=False):
            data = keccak(signature)[:4] + b"".join(w.to_bytes(32, "big") for w in args)
            return vm.apply_message(state, Message(800_000, account, sender, 0, data, runtime, is_static=static), tx)
        expected = {}
        snapshots = []
        for (a, b, k, amount), path in zip(changes, paths):
            args = (a, b, k, amount)
            assert call(b"put(address,bytes32,uint256,uint256)", args, static=True).is_error
            assert not call(b"put(address,bytes32,uint256,uint256)", args).is_error
            expected[path] = amount
            observed = []
            for candidate in paths:
                slot = bytes(32)
                for component in candidate:
                    slot = keccak(component.to_bytes(32, "big") + slot)
                value = state.get_storage(account, int.from_bytes(slot, "big"))
                read = call(b"get(address,bytes32,uint256)", candidate, static=True)
                assert value == expected.get(candidate, 0)
                assert not read.is_error and read.output == value.to_bytes(32, "big")
                observed.append(value)
            snapshots.append(observed)
        assert call(b"put(address,bytes32,uint256,uint256)", (2**160, tag, key, 1)).is_error
        return snapshots

    actual = observe(artifact)
    if reference:
        assert observe(reference) == actual


def check_allowances(artifact):
    check_solc_layout(artifact, "uint256 revision; mapping(address => mapping(address => uint256)) allowances;")
    state, account, sender, tx, vm, runtime = deploy_cancun(artifact)
    alice, bob, carol = 2**159 + 7, 2**160 - 1, 0xdead
    assert artifact["manifest"]["validationScope"] == "nested-address-mapping-storage-v1"

    def call(signature, *args, static=False):
        data = keccak(signature)[:4] + b"".join(value.to_bytes(32, "big") for value in args)
        return vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime, is_static=static), tx)

    def location(owner, spender):
        row = keccak(owner.to_bytes(32, "big") + (1).to_bytes(32, "big"))
        return int.from_bytes(keccak(spender.to_bytes(32, "big") + row), "big")

    expected = {}
    state.set_storage(account, 0, 73)
    for owner, spender, amount in [(alice, bob, 17), (bob, alice, 29), (alice, carol, 2**255), (alice, bob, 0)]:
        assert call(b"approve(address,address,uint256)", owner, spender, amount, static=True).is_error
        outcome = call(b"approve(address,address,uint256)", owner, spender, amount)
        assert not outcome.is_error and not outcome.output
        expected[owner, spender] = amount
        for pair in [(alice, bob), (bob, alice), (alice, carol), (carol, alice)]:
            word = expected.get(pair, 0)
            read = call(b"allowance(address,address)", *pair, static=True)
            assert not read.is_error and read.output == word.to_bytes(32, "big")
            assert state.get_storage(account, location(*pair)) == word
        assert state.get_storage(account, 0) == 73 and state.get_storage(account, 1) == 0
    assert call(b"approve(address,address,uint256)", 2**160, bob, 1).is_error
    assert call(b"approve(address,address,uint256)", alice, 2**160, 1).is_error


def check_deposits(artifact):
    check_solc_layout(artifact, "mapping(address => uint256) credits;")
    state, account, first, tx, vm, runtime = deploy_cancun(artifact)
    second = (0x123456).to_bytes(20, "big")
    manifest = artifact["manifest"]
    assert manifest["validationScope"] == "terminal-payment-storage-v6"
    field, = artifact["storageLayout"]["storage"]
    assert field["slot"] == "0"
    mapping = artifact["storageLayout"]["types"][field["type"]]
    assert mapping["encoding"] == "mapping" and mapping["key"] == "t_address"
    expected = {first: 0, second: 0}
    for caller in expected:
        state.set_balance(caller, 100)
    for caller, value in [(first, 9), (second, 20), (first, 12), (second, 0)]:
        payload = keccak(b"deposit()")[:4]
        result = vm.apply_message(state, Message(500_000, account, caller, value, payload, runtime), tx)
        assert not result.is_error and not result.output
        logs = result.get_log_entries()
        assert logs == ((account, (int.from_bytes(keccak(b"Deposited(address,uint256)"), "big"),
                                   int.from_bytes(caller, "big")), value.to_bytes(32, "big")),)
        expected[caller] += value
        assert state.get_balance(account) == sum(expected.values())
        for who, amount in expected.items():
            padded = who.rjust(32, b"\0")
            slot = int.from_bytes(keccak(padded + bytes(32)), "big")
            assert state.get_storage(account, slot) == amount
            read = keccak(b"credit(address)")[:4] + padded
            view = vm.apply_message(state, Message(500_000, account, first, 0, read, runtime, is_static=True), tx)
            assert not view.is_error and int.from_bytes(view.output, "big") == amount
        assert not state.get_storage(account, 0)
    slot = int.from_bytes(keccak(first.rjust(32,b"\0") + bytes(32)),"big")
    selector = keccak(b"debit(uint256)")[:4]
    state.set_code(first,bytes.fromhex("60ab5f5360015ffd"))
    paid_before=state.get_balance(first),state.get_balance(account),state.get_storage(account,slot)
    refused=vm.apply_message(state,Message(500_000,account,first,0,selector+(1).to_bytes(32,"big"),runtime),tx)
    assert refused.is_error and refused.output==b"\xab" and not refused.get_log_entries()
    assert paid_before==(state.get_balance(first),state.get_balance(account),state.get_storage(account,slot))
    state.set_code(first,b"")
    for amount in [22, 20, 1]:
        data = selector + amount.to_bytes(32,"big")
        result = vm.apply_message(state, Message(500_000,account,first,0,data,runtime),tx)
        old = expected[first]
        assert result.is_error == (amount > old)
        if amount > old:
            assert result.output == keccak(b"Insufficient(uint256,uint256)")[:4] + old.to_bytes(32,"big") + amount.to_bytes(32,"big")
        else:
            expected[first] -= amount
        assert state.get_storage(account,slot) == expected[first]
    state.set_storage(account,slot,2**256-1)
    before = state.get_balance(account),state.get_balance(first)
    overflow = vm.apply_message(state,Message(500_000,account,first,1,keccak(b"deposit()")[:4],runtime),tx)
    assert overflow.is_error and overflow.output == bytes.fromhex("4e487b71") + (17).to_bytes(32,"big")
    assert not overflow.get_log_entries() and state.get_storage(account,slot) == 2**256-1
    assert before == (state.get_balance(account),state.get_balance(first))


def check_maps(artifact, project, init_statements=()):
    def spans(encoded):
        current = None
        for entry in encoded.split(";"):
            if entry:
                current = tuple(int(x) for x in entry.split(":"))
            yield current

    runtime = bytes.fromhex(artifact["deployedBytecode"][2:])
    creation = bytes.fromhex(artifact["bytecode"][2:])
    initializer = creation[:-len(runtime)]
    statements = []
    for pc, (start, size, idx) in zip(instructions(initializer), spans(artifact["sourceMap"]), strict=True):
        opcode = initializer[pc]
        if idx < 0:
            assert (start, size, idx) == (-1, -1, -1) and opcode != 0x55
            continue
        # CODECOPY, CODESIZE and the final RETURN belong to generated construction code.
        assert opcode not in (0x38, 0x39, 0xf3)
        if opcode in (0x55, 0xfd):  # SSTORE or a source guard's REVERT
            path = project / unquote(artifact["sourceUris"][idx])
            statements.append(path.read_bytes()[start:start + size].decode().strip())
    assert statements == list(init_statements)
    locations = set()
    for pc, (start, size, idx) in zip(instructions(runtime), spans(artifact["deployedSourceMap"]), strict=True):
        if idx >= 0:
            path = project / unquote(artifact["sourceUris"][idx])
            text = path.read_bytes()[start:start + size].decode()
            locations.add(text.split("(", 1)[0].split()[-1])
    assert locations == {m["name"] for m in artifact["abi"] if m["type"] == "function"}


def check_lsp(exe):
    import io
    uri = 'file:///project/one%20register.tenet'
    source = 'contract A:\n  view ok() -> U256:\n    U256.zero()\n'
    requests = [
        (1, "initialize", {}), (None, "initialized", {}),
        (None, "textDocument/didOpen", {"textDocument": {"uri": uri, "text": source, "version": 1}}),
        ('symbols"1', "textDocument/documentSymbol", {"textDocument": {"uri": uri}}),
        (None, "textDocument/didChange", {"textDocument": {"uri": uri, "version": 2},
                                         "contentChanges": [{"text": source + '# 🐍\nwrong 🐍)\n'}]}),
        (None, "textDocument/didClose", {"textDocument": {"uri": uri}}),
        (-2, "shutdown", {}), (None, "exit", {}),
    ]
    frames = bytearray()
    for request_id, method, params in requests:
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        payload = json.dumps(message, ensure_ascii=False).encode()
        frames.extend(f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload)
    result = subprocess.run([exe, "lsp"], input=frames, capture_output=True, check=True, timeout=10)
    stream = io.BytesIO(result.stdout)
    messages = []
    while header := stream.readline():
        assert header.startswith(b"Content-Length: ") and stream.readline() == b"\r\n"
        messages.append(json.loads(stream.read(int(header.split(b":")[1]))))
    initialized, opened, symbols, changed, closed, shutdown = messages
    assert initialized["result"]["capabilities"]["textDocumentSync"]["change"] == 1
    assert opened["params"]["diagnostics"] == closed["params"]["diagnostics"] == []
    assert symbols["id"] == 'symbols"1' and len(symbols["result"]) == 2
    assert symbols["result"][1]["location"]["range"]["start"] == {"line": 1, "character": 2}
    unbalanced = next(d for d in changed["params"]["diagnostics"] if "delimiter" in d["message"])
    assert unbalanced["range"]["start"] == {"line": 4, "character": 8}
    assert shutdown == {"jsonrpc": "2.0", "id": -2, "result": None}


EQUATION_LAW = """import Base
import ./math.tenet as Math
law double_is_add:
  for +x: Word(256n)
  {Math.double(x) == Word.add(256n, x, x) : Word(256n)}
"""
EQUATION_PROOF = """import Base
import ./LAWS.tenet as Laws
def Laws.double_is_add(x):
  {==}
"""


# These controls exercise explicit, separately supplied equation proofs and
# their dependency reports. The published Math project uses entry receipts.
def equation_project(path):
    path.mkdir()
    shutil.copyfile(ROOT / "examples/word-views/math.tenet", path / "math.tenet")
    (path / "LAWS.tenet").write_text(EQUATION_LAW)
    (path / "PROOF.tenet").write_text(EQUATION_PROOF)


def main():
    if not os.environ.get("TENET_BEND"):
        raise SystemExit("set TENET_BEND to the pinned Bend checkout")
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        exe = work / "tenet"
        subprocess.run(["silk", "build"], check=True, cwd=ROOT)
        shutil.copy2(ROOT / "build/x86_64-unknown-linux-gnu/dev/tenet", exe)
        check_lsp(exe)
        project = work / "project with spaces"
        equation_project(project)

        def run(*args, success=True, env=None):
            result = subprocess.run([exe, *args], cwd=project, capture_output=True, text=True, env=env)
            if (result.returncode == 0) != success:
                raise AssertionError(f"tenet {args} returned {result.returncode}\n{result.stdout}{result.stderr}")
            return result.stdout + result.stderr

        laws = (project / "LAWS.tenet").read_bytes()
        header = run("laws", "math.tenet")
        assert "view double(+x: U256)" in header and header.endswith(laws.decode())
        assert "U256.add_wrap(x, x)" not in header
        run("prove", "--check-only", "PROOF.tenet")
        run("prove", "--check-only", "PROOF.tenet", "-o", "checked.bendtt", success=False)
        assert not (project / "checked.bendtt").exists()
        run("prove", "PROOF.tenet", "-o", "checked.bendtt")
        assert (project / "checked.bendtt").stat().st_size > 0
        assert "ALL PROOFS CHECK" in run("kernel", "checked.bendtt")
        raw = project / "bad.bendtt"
        for book, reason in [
            ("dup : ∀x:<a> -> Σa:<a> -> <a> = λx => (x, x)", "native live check rejected dup"),
            ("again : ∀x:<a> -> <a> = λx => (again x)", "native live check rejected again"),
            ("f : <a> = g\ng : <a> = .a", "native live check rejected f"),
            ("f : <a,a> = .a", "invalid native BendTT syntax"),
            ("f : <a> = .b", "native type check rejected f"),
            ("bad : {.a == .b : <a,b>} = {==}", "native type check rejected bad"),
            ("bad : ∀x:<a> -> <a> = λ-x => .a", "native type check rejected bad"),
            ("bad : ∀x:<a,b> -> <a> = λ{.a: .a; λ{}}", "native type check rejected bad"),
            ("opaque secret : <a,b> = .a\nbad : {secret == .a : <a,b>} = {==}",
             "native type check rejected bad"),
        ]:
            raw.write_text(book)
            assert reason in run("kernel", raw.name, success=False)
        for book in [
            "f : ∀x:<a,b> -> <a,b> = λx => !v=x; v",
            "f : ∀p:(Σx:<a> -> <b>) -> <a> = λ{(,): λx => λy => x}",
            "f : ∀x:<a,b> -> <a,b> = λ{.a: .a; λ{.b: .b; λ{}}}",
            "opaque secret : <a,b> = .a\nopaque proof : {secret == .a : <a,b>} = {==}",
        ]:
            raw.write_text(book)
            assert "ALL PROOFS CHECK" in run("kernel", raw.name)
        # Empty PATH and an invalid override exercise the actual native entry point.
        home = work / "empty home"
        home.mkdir()
        missing = home / "missing-bendtt"
        isolated = {"HOME": str(home), "PATH": "", "TENET_BENDTT": str(missing)}
        run("build", env=isolated)
        assert not (home / ".cache/tenet/verifiers").exists()
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        # A native word module and its comparison laws need only the Tenet binary.
        no_tools = {"HOME": str(home), "PATH": str(home / "empty-path")}
        check_templates(run, project, no_tools)
        structural = check_structural_patterns(run, project, no_tools)
        register_proof = ROOT / "examples/register/PROOF.tenet"
        run("prove", "--check-only", register_proof, env=no_tools)
        run("build", register_proof, "-o", "offline-register.json", env=no_tools)
        native_register = json.loads((project / "offline-register.json").read_bytes())
        assert native_register["manifest"]["kernels"] == ["silk"]
        check_register(native_register)
        modified_register = project / "modified-register"
        shutil.copytree(register_proof.parent, modified_register)
        implementation = modified_register / "register.tenet"
        implementation.write_text(implementation.read_text().replace("U256.add_wrap(old, delta)", "delta"))
        old_image = (project / "offline-register.json").read_bytes()
        assert "native type check rejected" in run("build", modified_register / "PROOF.tenet", "-o",
                                                   "offline-register.json", env=no_tools, success=False)
        assert (project / "offline-register.json").read_bytes() == old_image
        frame_proof = ROOT / "examples/frame-context/PROOF.tenet"
        run("build", frame_proof, "-o", "offline-frame.json", env=no_tools)
        native_frame = json.loads((project / "offline-frame.json").read_bytes())
        assert native_frame["manifest"]["kernels"] == ["silk"]
        check_frame_context(native_frame)
        records_proof = ROOT / "examples/records/PROOF.tenet"
        run("build", records_proof, "-o", "offline-records.json", env=no_tools)
        check_records(json.loads((project / "offline-records.json").read_bytes()))
        allowance_proof = ROOT / "examples/allowances/PROOF.tenet"
        run("build", allowance_proof, "-o", "offline-allowances.json", env=no_tools)
        check_allowances(json.loads((project / "offline-allowances.json").read_bytes()))
        deposits_proof = ROOT / "examples/deposits/PROOF.tenet"
        run("build", deposits_proof, "-o", "offline-deposits.json", env=no_tools)
        check_deposits(json.loads((project / "offline-deposits.json").read_bytes()))
        typed_events = ROOT / "examples/typed-events/PROOF.tenet"
        run("build", typed_events, "-o", "offline-events.json", env=no_tools)
        check_typed_events(json.loads((project / "offline-events.json").read_bytes()))
        map_proof = project / "word-map-proof.bend"
        map_law = (
            "import Base\nimport Tenet.WordMap as M\nimport Tenet.Maps as W\nimport Tenet.Numbers as N\n"
            "def store_reads_back(+table: W.Table,+key: Word(160n),+value: N.U256) ->\n"
            "    {W.get(W.put(table,key,value),key) == value : N.U256}:\n  M.updated(table,key,value)\n"
        )
        map_proof.write_text(map_law)
        run("prove", "--check-only", map_proof.name, env=no_tools)
        map_proof.write_text(map_law.replace(" == value :", " == Word.inc(256n,value) :"))
        assert "native type check rejected" in run("prove", "--check-only", map_proof.name, env=no_tools, success=False)
        arrows = project / "arrows.bend"
        arrows.write_text("import Base\ndef choose() ->\n    Bool -> Bool -> Bool:\n  x => y =>\n"
                          "    keep = x\n    keep\ndef first() -> {choose(True{},False{}) == True{} : Bool}: {==}\n")
        run("prove", "--check-only", arrows.name, env=no_tools)
        arrows.write_text(arrows.read_text() + "def unfinished() ->\n")
        run("prove", "--check-only", arrows.name, env=no_tools, success=False)
        run("build", "-o", "native.json", env=no_tools)
        assert (project / "native.json").read_bytes() == image
        run("prove", "--check-only", "PROOF.tenet", env=no_tools)
        # Exercise a user-defined data type across an import and reduce both
        # arms in law bodies without the source bootstrap.
        (project / "choice.bend").write_text(
            "import Base\ntype Choice is Data:\n  Empty{}\n  Mark{word: Word(256n), active: Bool}\n"
        )
        match_source = (
            "import Base\nimport ./choice.bend as T\n"
            "def active(c: T.Choice) -> Bool:\n  match c:\n"
            "    case T.Empty{}: False{}\n    case T.Mark{w,a}: a\n"
            "def yes() -> {active(T.Mark{Word.zero(256n),True{}}) == True{} : Bool}: {==}\n"
            "def no() -> {active(T.Empty{}) == False{} : Bool}: {==}\n"
        )
        match_path = project / "match.bend"
        match_path.write_text(match_source)
        run("prove", "--check-only", match_path.name, env=no_tools)
        for rejected in (match_source.replace("case T.Empty{}: False{}", "case T.Empty{}: True{}"),
                         match_source.replace("    case T.Empty{}: False{}\n", ""),
                         match_source.replace("case T.Mark{w,a}: a", "case T.Empty{}: False{}"),
                         match_source.replace("T.Mark{Word.zero(256n),True{}}", "T.Mark{True{}}")):
            match_path.write_text(rejected)
            run("prove", "--check-only", match_path.name, env=no_tools, success=False)
        match_path.write_text(match_source)
        functions = project / "polymorphic.bend"
        functions.write_text(
            "import Base\n"
            "def keep(-A: Type,x: A) -> A: x\n"
            "def apply(-A: Type,f: A -> A,x: A) -> A: f(x)\n"
            "def curried(-A: Type,f: A -> A) -> A -> A: x => apply(A,f,x)\n"
            "def choose(-A: Type,flag: Bool,x: A,y: A) -> A:\n  match flag:\n"
            "    case True{}: x\n    case False{}: y\n"
            "def lt(x: Word(256n),y: Word(256n)) -> Bool: Cmp.is_lt(Word.cmp(256n,x,y))\n"
            "def branch() -> {choose(Bool,True{},False{},True{}) == False{} : Bool}: {==}\n"
            "def ordering() -> {curried(Bool,Bool.not,keep(Bool,True{})) == False{} : Bool}: {==}\n"
            "def identity() -> {apply(Bool,x => x,True{}) == True{} : Bool}: {==}\n"
        )
        run("prove", "--check-only", functions.name, env=no_tools)
        recursive = project / "recursive.bend"
        traversal = (
            "import Base\ntype Chain is Data:\n  End{}\n  Link{next: Chain}\n"
            "def parity(value: Chain) -> Bool:\n  match value:\n"
            "    case End{}: False{}\n    case Link{next}: Bool.not(parity(next))\n"
            "def even() -> {parity(Link{Link{End{}}}) == False{} : Bool}: {==}\n"
        )
        recursive.write_text(traversal)
        run("prove", "--check-only", recursive.name, env=no_tools)
        recursive.write_text(traversal.replace("parity(next)", "parity(Link{Link{next}})"))
        assert "native live check rejected parity" in run("prove", "--check-only", recursive.name,
                                                         env=no_tools, success=False)
        recursive.write_text(traversal)
        rewrite = project / "rewrite.bend"
        rewrites = (
            "import Base\n"
            "def flip(+a: Bool,+b: Bool,e: {a == b : Bool}) -> {Bool.not(a) == Bool.not(b) : Bool}:\n"
            "  %e : {Bool.not(a) == Bool.not(_) : Bool}\n  {==}\n"
            "def trans(+a: Bool,+b: Bool,+c: Bool,p: {a == b : Bool},q: {b == c : Bool}) -> {a == c : Bool}:\n"
            "  %q : {a == _ : Bool}; p\n"
            "def depend(+x: Bool,+y: Bool,e: {x == y : Bool}) -> {e == e : {x == y : Bool}}:\n"
            "  %p@e : {p == p : {x == _ : Bool}}\n  {==}\n"
        )
        rewrite.write_text(rewrites)
        run("prove", "--check-only", rewrite.name, env=no_tools)
        rewrite.write_text(rewrites.replace("%q : {a == _ : Bool}", "%q : {c == _ : Bool}"))
        run("prove", "--check-only", rewrite.name, env=no_tools, success=False)
        rewrite.write_text(rewrites)
        scalars = project / "nominal-views"
        scalars.mkdir()
        (scalars / "views.tenet").write_text(
            "import Base\ncontract Scalars:\n"
            "  view flag(x: Bool) -> Bool:\n    x\n"
            "  view digest(x: Bytes32) -> Bytes32:\n    x\n"
            "  view signed(x: I256) -> I256:\n    x\n"
        )
        (scalars / "LAWS.tenet").write_text(
            "import Base\nimport ./views.tenet as V\nimport Tenet.I256 as I\nimport Tenet.Bytes32 as B\n"
            "law flag:\n  for +x: Bool\n  {V.flag(x) == x : Bool}\n"
            "law digest:\n  for +x: B.Bytes32\n  {V.digest(x) == x : B.Bytes32}\n"
            "law signed:\n  for +x: I.I256\n  {V.signed(x) == x : I.I256}\n"
        )
        proof = scalars / "PROOF.tenet"
        proof.write_text("import Base\nimport ./LAWS.tenet as L\n"
                         "def L.flag(x): {==}\ndef L.digest(x): {==}\ndef L.signed(x): {==}\n")
        scalar_image = scalars / "native.json"
        run("build", proof, "-o", scalar_image, env=no_tools)
        native_scalars = json.loads(scalar_image.read_bytes())
        assert native_scalars["manifest"]["kernels"] == ["silk"]
        clauses = project / "clauses.bend"
        clauses.write_text(
            "import Base\nlaw choose:\n  for +x: Bool\n  exs y: Bool\n  {y == x : Bool}\n"
            "law refined:\n  for row: Bool where {row == True{} : Bool}\n  exs proof: Unit\n  Unit\n"
        )
        witnesses = project / "witnesses.bend"
        witnesses.write_text("import Base\nimport ./clauses.bend as L\n"
                             "def L.choose(x): (x,{==})\ndef L.refined(row): (Unit{},Unit{})\n")
        run("prove", "--check-only", witnesses.name, env=no_tools)
        valid = witnesses.read_text()
        witnesses.write_text(valid.replace("(x,{==})", "(True{},{==})"))
        run("prove", "--check-only", witnesses.name, env=no_tools, success=False)
        witnesses.write_text(valid)
        quantities = project / "quantity-families.bend"
        quantities.write_text(
            "import Base\ntype Parcel<q,-A: Kind(q)> is Kind(q):\n  Wrapped{item: A}\n"
            "def pack(q,-A: Kind(q),x: A) -> Parcel<q,A>: Wrapped{x}\n"
            "def extract(q,-A: Kind(q),p: Parcel<q,A>) -> A:\n  match p:\n    case Wrapped{v}: v\n"
            "def same() -> {extract(&2,Bool,pack(&2,Bool,True{})) == True{} : Bool}: {==}\n"
        )
        run("prove", "--check-only", quantities.name, env=no_tools)
        closures = project / "local-functions.bend"
        closures.write_text(
            "import Base\ndef twice(+x: Bool) -> Bool: Bool.and(x,x)\n"
            "def curried(x: Bool) -> Bool -> Bool: y => Bool.or(x,y)\n"
            "def local(x: Bool) -> Bool:\n  both: @+arg: Bool -> Bool = +arg => Bool.and(arg,arg)\n  both(x)\n"
            "def chained(x: Bool,y: Bool) -> Bool: curried(x)(y)\n"
            "def cloned(x: Bool) -> Bool:\n  f = twice\n  f(x)\n"
            "def yes() -> {local(chained(True{},False{})) == cloned(True{}) : Bool}: {==}\n"
        )
        run("prove", "--check-only", closures.name, env=no_tools)
        continuation = project / "native-continuation.bend"
        positive = (
            "import Base\ntype Run<-A: Data> is Type:\n"
            "  HaltWith{value: A}\n  Next{step: Bool -> Run<A>}\n"
            "def advance(-A: Data,r: Run<A>,flag: Bool) -> Run<A>:\n  match r:\n"
            "    case HaltWith{v}: HaltWith{v}\n    case Next{k}: k(flag)\n"
            "def applies() -> {advance(Bool,Next{x => HaltWith{x}},True{}) == HaltWith{True{}} : Run<Bool>}: {==}\n"
        )
        continuation.write_text(positive)
        run("prove", "--check-only", continuation.name, env=no_tools)
        continuation.write_text(positive.replace("HaltWith{", "Done{"))
        run("prove", "--check-only", continuation.name, env=no_tools, success=False)
        for domain in ("Run<A> -> Bool", "(Run<A>) -> Bool", "@item: Run<A> -> Bool"):
            continuation.write_text(positive.replace("Bool -> Run<A>", domain))
            rejected = run("prove", "--check-only", continuation.name, env=no_tools, success=False)
            assert "recursive datatype occurs in a function field domain" in rejected
            assert "set TENET_BEND" not in rejected
        continuation.write_text(positive.replace("Bool -> Run<A>", "Bool -> ((Run<A>))"))
        run("prove", "--check-only", continuation.name, env=no_tools)
        lexical = project / "field-binder-scope.bend"
        lexical.write_text(
            "import Base\ntype Observer is Type:\n  Watch{-Observer: Data, observe: Observer -> Bool}\n"
            "def watcher() -> Observer: Watch{Bool, x => x}\n"
        )
        run("prove", "--check-only", lexical.name, env=no_tools)
        matrix = project / "case-table.bend"
        cases = (
            "import Base\ntype Choice is Data:\n  Blank{}\n  Mark{flag: Bool}\n"
            "def choose(p: Bool,x: Choice,y: Choice,z: Bool) -> Bool:\n  match x y:\n"
            "    case Blank{} Blank{}: p\n    case Blank{} Mark{v}: v\n"
            "    case Mark{v} Mark{w}: v\n    case Mark{v} Blank{}: z\n"
            "def order() -> {choose(False{},Mark{True{}},Mark{False{}},False{}) == True{} : Bool}: {==}\n"
        )
        matrix.write_text(cases)
        run("prove", "--check-only", matrix.name, env=no_tools)
        for bad in (cases.replace("    case Mark{v} Blank{}: z\n", ""),
                    cases.replace("case Mark{v} Blank{}: z", "case Blank{} Mark{v}: v"),
                    cases.replace("case Mark{v} Mark{w}: v", "case Mark{v} Mark{w}: w")):
            matrix.write_text(bad)
            run("prove", "--check-only", matrix.name, env=no_tools, success=False)
        matrix.write_text(cases)
        flags = project / "native-flags.bend"
        flags.write_text(
            "import Base\nimport Tenet.BoolABI as B\n"
            "def yes() -> {B.decode(B.word(True{})) == Some{True{}} : Maybe<&2,Bool>}: {==}\n"
            "def reject() -> {B.decode(WCon{False{},WCon{True{},Word.zero(254n)}}) == None{} : Maybe<&2,Bool>}: {==}\n"
            "def items(v: Bool) -> List<&2,Bool>: Con{v,Nil{}}\n"
        )
        run("prove", "--check-only", flags.name, env=no_tools)
        signed = project / "native-signed.bend"
        signed.write_text("import Base\nimport Tenet.I256 as I\n"
                          "def same(x: Word(256n)) -> {I.to_word(I.from_word(x)) == x : Word(256n)}: {==}\n")
        run("prove", "--check-only", signed.name, env=no_tools)
        namespaced = project / "box.bend"
        namespaced.write_text(
            "import Base\ntype Box is Data:\n  Stored{flag: Bool}\n"
            "def Box.get(box: Box) -> Bool:\n  match box:\n    case Stored{flag}: flag\n"
            "def Construct.box(x: Bool) -> Box: Stored{x}\n"
        )
        methods = project / "methods.bend"
        methods.write_text("import Base\nimport ./box.bend as B\n"
                           "def keeps() -> {B.Box.get(B.Construct.box(True{})) == True{} : Bool}: {==}\n")
        run("prove", "--check-only", methods.name, env=no_tools)
        family = project / "family.bend"
        generic = (
            "import Base\n"
            "type Chain<-A: Data> is Data:\n  Last{value: A}\n  Next{rest: Chain<A>}\n"
            "def last(-A: Data,x: Chain<A>) -> A:\n  match x:\n"
            "    case Last{v}: v\n    case Next{rest}: last(A,rest)\n"
            "def keeps() -> {last(Bool,Next{Last{True{}}}) == True{} : Bool}: {==}\n"
        )
        family.write_text(generic)
        run("prove", "--check-only", family.name, env=no_tools)
        family.write_text(generic.replace("Next{Last{True{}}}", "Next{Last{0n}}"))
        run("prove", "--check-only", family.name, env=no_tools, success=False)
        family.write_text(generic)
        vacant = project / "vacant.bend"
        empty = ("import Base\ntype Vacant is Data:\ndef vac(x: Vacant) -> Bool:\n  match x:\n"
                 "def absurd(x: Empty) -> Bool:\n  match x:\n")
        vacant.write_text(empty)
        run("prove", "--check-only", vacant.name, env=no_tools)
        vacant.write_text(empty.replace("x: Vacant", "x: Bool"))
        run("prove", "--check-only", vacant.name, env=no_tools, success=False)
        vacant.write_text(empty)
        products = project / "products.bend"
        terms = (
            "import Base\n"
            "def claim() -> &x: Bool -> {x == True{} : Bool}: (True{},{==})\n"
            "def signs() -> Bool & Bool: (True{},False{})\n"
            "def order() -> {Pair.fst(Bool,Bool,signs()) == True{} : Bool}: {==}\n"
            "def identity() -> @x: Bool -> {x == x : Bool}: x => {==}\n"
            "def annotated() -> Bool: {True{} : Bool}\n"
        )
        products.write_text(terms)
        run("prove", "--check-only", products.name, env=no_tools)
        products.write_text(terms.replace("(True{},{==})", "(False{},{==})"))
        run("prove", "--check-only", products.name, env=no_tools, success=False)
        products.write_text(terms)
        proof_path = project / "PROOF.tenet"
        original_proof = proof_path.read_text()
        for proof in (original_proof.replace("{==}", "False{}"),
                      original_proof.split("def Laws.")[0],
                      original_proof + original_proof[original_proof.index("def Laws."):]):
            proof_path.write_text(proof)
            run("build", "-o", "native.json", env=no_tools, success=False)
            assert (project / "native.json").read_bytes() == image
        proof_path.write_text(original_proof)
        parsed = json.loads(image)
        manifest = parsed["manifest"]
        assert manifest["kernels"] == ["silk"] and manifest["verifier"] == "Silk"
        assert manifest["lawsFileSha256"] == hashlib.sha256(laws).hexdigest()
        law, = manifest["laws"]
        assert manifest["sourcesSha256"][law["module"]] == hashlib.sha256(laws).hexdigest()
        assert law["sha256"] == hashlib.sha256(laws[law["start"]:law["end"]]).hexdigest()
        for field, key in [("bytecode", "creationSha256"), ("deployedBytecode", "runtimeSha256")]:
            assert manifest[key] == hashlib.sha256(bytes.fromhex(parsed[field][2:])).hexdigest()
        assert parsed["contractName"] == "Math" and manifest["backend"] == "validated"
        assert [f["name"] for f in parsed["abi"]] == ["difference", "double"]
        check_maps(parsed, project)
        run_cancun(parsed)
        run("build", "-o", "again.json")
        assert (project / "again.json").read_bytes() == image
        rejected_book = project / "checked.bendtt"
        prior_book = rejected_book.read_bytes()
        untrusted = project / "wrong-bendtt"
        untrusted.write_bytes(b"untrusted verifier")
        for path, diagnostic in [(missing, "missing-bendtt"), (untrusted.name, "SHA-256 mismatch")]:
            env = {**isolated, "TENET_BENDTT": str(path)}
            assert diagnostic in run("build", "--release", success=False, env=env)
            assert diagnostic in run("prove", "--verdict", "PROOF.tenet", "-o", rejected_book.name,
                                     success=False, env=env)
            assert artifact.read_bytes() == image and rejected_book.read_bytes() == prior_book

        kernel = subprocess.check_output([exe, "verifier", "--install"], text=True).strip()
        verified_env = {"HOME": str(home), "PATH": "", "TENET_BENDTT": kernel}
        verdict_only = {"PATH": "", "HOME": str(home), "TENET_BENDTT": kernel}
        check_imported_law_order(run, project, no_tools, verified_env)
        run("prove", "--verdict", ROOT / "tools/fixtures/trace-instances.tenet", "-o", "trace.bendtt", env=verified_env)
        trace_defs = {block.split(" : ", 1)[0].removeprefix("opaque ")
                      for block in (project / "trace.bendtt").read_text().strip().split("\n\n")}
        invariants = {name for name in trace_defs if re.fullmatch(r"observations_3a_deployed_7e_\d+\.arg2", name)}
        assert len(invariants) == 2, invariants
        assert all(".stage" not in name and "tenetSlot" not in name for name in trace_defs)
        run("prove", "--verdict", ROOT / "examples/templates/PROOF.tenet", "-o", "templates.bendtt", env=verdict_only)
        exported = (project / "templates.bendtt").read_text()
        assert ".parameter0" in exported and ".arg0" in exported and ".generic0" in exported
        run("build", "--release", ROOT / "examples/templates/PROOF.tenet", "-o", "templates-release.json", env=verdict_only)
        assert json.loads((project / "templates-release.json").read_bytes())["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        run("prove", "--verdict", register_proof, "-o", "register.bendtt", env=verdict_only)
        run("build", "--release", register_proof, "-o", "release-register.json", env=verdict_only)
        release_register = json.loads((project / "release-register.json").read_bytes())
        assert release_register["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        assert release_register["bytecode"] == native_register["bytecode"]
        assert release_register["deployedBytecode"] == native_register["deployedBytecode"]
        run("build", "--release", scalars / "PROOF.tenet", "-o", scalar_image, env=verified_env)
        release_scalars = json.loads(scalar_image.read_bytes())
        assert release_scalars["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        assert release_scalars["deployedBytecode"] == native_scalars["deployedBytecode"]
        run("prove", "--verdict", witnesses.name, env=verified_env)
        run("prove", "--verdict", quantities.name, env=verified_env)
        run("prove", "--verdict", closures.name, env=verified_env)
        run("prove", "--verdict", continuation.name, env=verified_env)
        run("prove", "--verdict", lexical.name, env=verified_env)
        run("prove", "--verdict", matrix.name, env=verified_env)
        run("prove", "--verdict", structural.name, env=verified_env)
        run("prove", "--verdict", flags.name, env=verified_env)
        run("prove", "--verdict", signed.name, env=verified_env)
        run("prove", "--verdict", methods.name, env=verified_env)
        run("prove", "--verdict", family.name, env=verified_env)
        run("prove", "--verdict", vacant.name, env=verified_env)
        run("prove", "--verdict", products.name, env=verified_env)
        run("prove", "--verdict", rewrite.name, env=verified_env)
        run("prove", "--verdict", recursive.name, env=verified_env)
        run("prove", "--verdict", functions.name, env=verified_env)
        run("prove", "--verdict", match_path.name, env=verified_env)
        checked = "Lean-built BendTT checked book"
        assert run("prove", "--verdict", "PROOF.tenet", env=verified_env).count(checked) == 1
        assert run("build", "--release", env=verified_env).count(checked) == 2
        image = artifact.read_bytes()
        # Replacing the supplied checker after its first authenticated replay must
        # stop the independent comparison replay and preserve the previous artifact.
        supplied = work / "supplied verifier"
        supplied.write_bytes(Path(kernel).read_bytes())
        with subprocess.Popen([exe, "build", "--release"], cwd=project,
                              env={**verified_env, "TENET_BENDTT": str(supplied)},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as child:
            assert child.stderr.readline().strip() == checked
            untrusted.replace(supplied)
            _, errors = child.communicate(timeout=120)
            assert child.returncode != 0 and "SHA-256 mismatch" in errors, errors
        assert artifact.read_bytes() == image
        released = json.loads(image)
        assert released["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        assert released == {**parsed, "manifest": {**manifest, "verifier": "BendTT",
                                                    "kernels": ["silk", "lean-bendtt"]}}
        assert len(manifest["comparisonBookSha256"]) == 64
        proof = project / "PROOF.tenet"
        original_proof = proof.read_bytes()
        for invalid in [original_proof.replace(b"{==}", b"?missing"),
                        b"import Base\n",
                        b"import Base\nimport ./LAWS.tenet as Laws\n"]:
            proof.write_bytes(invalid)
            run("build", "-o", "refused.json", success=False)
            run("build", success=False)
            assert not (project / "refused.json").exists() and artifact.read_bytes() == image
        proof.write_bytes(original_proof)
        source = project / "math.tenet"
        source.write_text(source.read_text().replace("U256.add_wrap(x, x)", "x"))
        run("build", success=False)
        assert artifact.read_bytes() == image and (project / "LAWS.tenet").read_bytes() == laws
        source.write_text(source.read_text() + "  entry write():\n    unknown\n")
        run("build", success=False)
        project = work / "register"
        shutil.copytree(ROOT / "examples/register", project)
        # Extend an equation-based contract to exercise the bootstrap emitter's
        # swap and Address ABI paths independently of the receipt-law compiler.
        (project / "LAWS.tenet").write_text("""import Base
import ./register.tenet as R
law saved:
  for +s: R.Register
  for delta: Word(256n)
  {R.last(R.advance(s,delta)) == R.current(s) : Word(256n)}
""")
        (project / "PROOF.tenet").write_text("""import Base
import ./register.tenet as R
import ./LAWS.tenet as L
def L.saved(s,delta):
  match s:
    case R.Register{value,previous}: {==}
""")
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_maps(json.loads(image), project)
        check_register(json.loads(image))
        register = project / "register.tenet"
        initial = register.read_text()
        register.write_text(initial + """
  entry swap():
    do Tx<Register, Unit>:
      old: U256 <- self.previous
      self.previous := self.value
      self.value := old

  entry preserve():
    do Tx<Register, Unit>:
      self.value := self.value
""")
        run("build", "--release")
        check_state_swap(json.loads(artifact.read_bytes()))
        register.write_text(initial)
        image = artifact.read_bytes()
        source = project / "register.tenet"
        original = source.read_text()
        for before, after in [("+old:", "old:"), ("return Unit{}", "returnUnit{}"),
                              ("return Unit{}", "Tx.send(Tx.caller(), U256.one())")]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        source.write_text(original + """
  view addressEcho(who: Address) -> Address:
    who

  entry touch():
    do Tx<Register, Unit>:
      who: Address <- Tx.caller()
      self.value := U256.one()
""")
        run("build", "--release")
        addresses = json.loads(artifact.read_bytes())
        method = next(m for m in addresses["abi"] if m.get("name") == "addressEcho")
        assert method["inputs"][0]["type"] == method["outputs"][0]["type"] == "address"
        state, account, sender, tx, vm, runtime = deploy_cancun(addresses)
        selector = keccak(b"addressEcho(address)")[:4]
        for who in [0, 0x2345, 2**160 - 1, 2**160, 2**256 - 1]:
            data = selector + who.to_bytes(32, "big")
            result = vm.apply_message(state, Message(500_000, account, sender, 0, data, runtime), tx)
            assert result.is_error == (who >= 2**160)
            if who < 2**160:
                assert result.output == data[4:]
        source.write_text(source.read_text().replace("who: Address <-", "who: U256 <-"))
        run("build", success=False)
        artifact.write_bytes(image)
        source.write_text(original.replace("self.previous := old", "self.previous := self.value"))
        run("build", success=False)
        assert artifact.read_bytes() == image
        project=work / "deposits"
        shutil.copytree(ROOT / "examples/deposits",project)
        run("build","--release")
        artifact=project / "tenet-artifact.json"
        image=artifact.read_bytes()
        check_deposits(json.loads(image))
        check_maps(json.loads(image),project)
        source=project / "deposits.tenet"
        original=source.read_text()
        for bad in [original.replace("U256.sub(old, amount, mine)", "U256.sub(amount, old, mine)"),
                    original.replace("U256.check_le(amount, old)", "U256.check_le(old, amount)"),
                    original.replace("Insufficient{old, amount}", "Insufficient{amount, old}")]:
            source.write_text(bad)
            run("build",success=False)
            assert artifact.read_bytes()==image
        source.write_text(original.replace("Tx.emit(Deposited{who, value})", "Tx.emit(Deposited{who, U256.one()})"))
        run("build",success=False)
        assert artifact.read_bytes()==image
        source.write_text(original.replace("Tx.fit(self.credits[who] +? value)", "U256.add_wrap(self.credits[who], value)"))
        run("build",success=False)
        assert artifact.read_bytes()==image
        project = work / "word-keys"
        shutil.copytree(ROOT / "examples/word-keys", project)
        run("build","--release")
        artifact=project / "tenet-artifact.json"
        prior=artifact.read_bytes()
        check_word_keys(json.loads(prior))
        source=project / "keys.tenet"
        original=source.read_text()
        for before,after in [("self.digests[digest] :=", "self.digests[index] :="),
                             ("self.accounts[owner][index] :=", "self.accounts[index][owner] :="),
                             ("self.numbers[index]", "self.numbers[digest]")]:
            source.write_text(original.replace(before,after))
            run("build",success=False)
            assert artifact.read_bytes()==prior
        project = work / "signed-map-keys"
        shutil.copytree(ROOT / "examples/signed-map-keys", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        prior = artifact.read_bytes()
        check_signed_map_keys(json.loads(prior))
        source = project / "sides.tenet"
        original = source.read_text()
        for before, after in [("[index][side] :=", "[value][side] :="), ("[side][index] :=", "[value][index] :=")]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == prior
        project = work / "map-records"
        shutil.copytree(ROOT / "examples/map-records", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        prior = artifact.read_bytes()
        check_map_records(json.loads(prior))
        source = project / "positions.tenet"
        original = source.read_text()
        for before,after in [(".open := open",".owner := open"),(".amount := amount"," := amount"),
                             (".amount := amount",".missing := amount"), (".digest := digest",".amount := digest")]:
            source.write_text(original.replace(before,after))
            run("build", success=False)
            assert artifact.read_bytes() == prior
        project = work / "map-values"
        shutil.copytree(ROOT / "examples/map-values", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        prior = artifact.read_bytes()
        check_map_values(json.loads(prior))
        source = project / "values.tenet"
        original = source.read_text()
        for before,after in [(":= enabled",":= index"), (":= owner",":= index"),
                             (":= digest",":= delta"), (":= delta",":= digest")]:
            source.write_text(original.replace(before,after))
            run("build", success=False)
            assert artifact.read_bytes() == prior
        project = work / "deep-maps"
        shutil.copytree(ROOT / "examples/deep-maps", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        prior = artifact.read_bytes()
        check_deep_maps(json.loads(prior))
        source = project / "registry.tenet"
        original = source.read_text()
        for wrong in ("[owner][key][key]", "[owner][tag]", "[owner][tag][key][key]"):
            source.write_text(original.replace("[owner][tag][key]", wrong))
            run("build", success=False)
            assert artifact.read_bytes() == prior
        project = work / "allowances"
        shutil.copytree(ROOT / "examples/allowances", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_allowances(json.loads(image))
        source = project / "allowances.tenet"
        original = source.read_text()
        for before, after in [("[owner][spender] :=", "[spender][owner] :="),
                              ("[owner][spender] :=", "[owner] :="),
                              ("[owner][spender] :=", "[owner][amount] :=")]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "transient"
        shutil.copytree(ROOT / "examples/transient", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_transient(json.loads(image))
        # Keep the original receipt and transient-restoration claims for this source mutation.
        target = project / "scratch.tenet"
        target.write_text(target.read_text().replace("self.scratch := original", "self.scratch := value"))
        run("build", success=False)
        assert artifact.read_bytes() == image
        project = work / "conditional-calls"
        shutil.copytree(ROOT / "examples/conditional-calls", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_conditional_calls(json.loads(image))
        contract = project / "router.tenet"
        original = contract.read_text()
        for before, after in [
            ("self.current := U256.add_wrap(self.current,U256.one())", "self.current := U256.zero()"),
            ("self.settled := U256.add(a,b,bound)", "self.settled := U256.mul(a,b,bound)"),
            ("self.settled := U256.add(a,b,bound)", "self.settled := U256.add(a,b,bound)\n      self.current := U256.add(a,b,bound)"),
            ("self.current := U256.sub(b,a,witness)", "self.current := U256.sub(b,a,witness)\n          self.settled := U256.sub(b,a,witness)"),
            ("Tx.need(U256.check_le(v,old), Short{old,v})", "Tx.need(U256.check_le(old,v), Short{old,v})"),
        ]:
            contract.write_text(original.replace(before,after,1))
            run("build", success=False)
            assert artifact.read_bytes() == image

        project = work / "conditional-writes"
        shutil.copytree(ROOT / "examples/conditional-writes", project)
        run("build", "--release")
        image = project / "tenet-artifact.json"
        verified = image.read_bytes()
        check_conditional_writes(json.loads(verified))
        router = project / "router.tenet"
        original = router.read_text()
        for source in (
            original.replace("if on:", "if amount:"),
            original.replace("Feed.render(self.left,input)", "Feed.render(self.right,input)"),
            original.replace("self.right := price\n      else:\n        self.right := value",
                             "self.right := price\n      else:\n        self.right := price"),
            original.replace("Feed.quote(value),target", "Feed.quote(U256.zero()),target"),
            original.replace("Tx.ask(Feed.quote(value),target)", "Tx.ask(Feed.settle(value),target)"),
            original.replace("self.total := U256.add_wrap(self.left,self.right)", "self.total := self.right", 1),
            original.replace("U256.sub(budget,value,bound)", "U256.sub(value,budget,bound)"),
            original.replace("Tx.send(to, value)\n", "Tx.send(to, value)\n        self.total := value\n", 1),
            original.replace("Tx.send(to, value)\n", "Tx.send(to, U256.zero())\n", 1),
            original.replace("self.left := value", "self.left := U256.add_wrap(value, value)"),
            original.replace("U256.sub_wrap(self.left, self.right)", "U256.add_wrap(self.left, self.right)"),
        ):
            router.write_text(source)
            run("build", success=False)
            assert image.read_bytes() == verified

        project = work / "entry-results"
        shutil.copytree(ROOT / "examples/entry-results", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        run("build", "--release")
        previous = artifact.read_bytes()
        checked = json.loads(previous)
        assert native["bytecode"] == checked["bytecode"] and native["abi"] == checked["abi"]
        check_entry_results(checked)
        source = project / "book.tenet"
        original = source.read_text()
        # Returning the old owner preserves the storage write, but violates
        # its output law. Both symbolic ABI buffers must stay compact in the diagnostic.
        source.write_text(original.replace("self.owner := who\n      return self.owner",
                                           "prior: Address <- self.owner\n      self.owner := who\n      return prior"))
        for command in (("build",), ("prove", "--check-only", "PROOF.tenet")):
            diagnostic = run(*command, success=False)
            assert "L.returns_owner" in diagnostic and "V.set_owner(" in diagnostic and "Over{" in diagnostic
            assert len(diagnostic) < 12_000 and artifact.read_bytes() == previous
        for before, after in [("return self.owner", "return self.open"), ("self.digest := hash\n      return self.digest","return hash"),
                              ("return self.digest", "return Bytes32.to_word(self.digest)"),
                              ("do Tx<Book, I256>:", "do Tx<Book, U256>:"),
                              ("return self.delta", "self.delta := value"),
                              ("return self.open", "return self.open\n      self.open := False{}")]:
            assert before in original
            source.write_text(original.replace(before,after))
            run("build", success=False)
            assert artifact.read_bytes()==previous

        project = work / "entry-bytes"
        shutil.copytree(ROOT / "examples/entry-bytes",project)
        run("build","--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        check_entry_bytes(json.loads(previous))
        source = project / "relay.tenet"
        original = source.read_text()
        for before, after in [("return data","return self.size"),("return received","return Bytes.length(received)"),
                              ("do Tx<Relay, Bytes>:","do Tx<Relay, Bytes32>:"),("self.size := Bytes.length(data)","self.size := data")]:
            source.write_text(original.replace(before,after))
            run("build",success=False)
            assert artifact.read_bytes()==previous

        project = work / "result-view"
        shutil.copytree(ROOT / "examples/result-view",project)
        run("build","--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        check_result_view(json.loads(previous))
        source = project / "limits.tenet"
        original = source.read_text()
        for after in ["self.budget := n\n      return self.budget",
                      "return n\n      return self.budget", "return True{}",
                      "Tx.send(Tx.caller(),n)\n      return self.budget"]:
            source.write_text(original.replace("return U256.sub(available,n,ok)",after))
            run("build",success=False)
            assert artifact.read_bytes()==previous

        for fixture in ("nominal-storage", "nominal-transient"):
            project = work / fixture
            shutil.copytree(ROOT / "examples" / fixture, project)
            run("build", "--release")
            artifact = project / "tenet-artifact.json"
            image = artifact.read_bytes()
            check_nominal_storage(json.loads(image), fixture == "nominal-transient")
            source = project / "main.tenet"
            original = source.read_text()
            mutations = [
                ("self.delta := old_amount", "self.delta := I256.from_word(U256.zero())"),
            ] if fixture == "nominal-transient" else [
                ("self.quote.digest := hash", "self.quote.digest := amount"),
                ("self.quote.delta := amount", "self.quote.delta := hash"),
                ("self.digest := self.quote.digest", "self.digest := self.quote.delta"),
                ("self.delta := I256.from_word(n)", "self.delta := n"),
                ("self.delta := I256.from_word(n)", "self.delta := Bytes32.from_word(n)"),
                ("self.quote.delta := amount", "self.quote.delta := 0"),
                ("    self.quote.digest\n", "    self.quote.delta\n"),
            ]
            for before, after in mutations:
                assert before in original
                source.write_text(original.replace(before, after))
                run("build", success=False)
                assert artifact.read_bytes() == image

        project = work / "record-fields"
        shutil.copytree(ROOT / "examples/records", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_records(json.loads(image))
        source = project / "ledger.tenet"
        original = source.read_text()
        for before, after in [("self.current.owner := owner","self.previous.owner := owner"),
                              ("self.current.live := live","self.current.live := credits"),
                              ("self.current.credits := credits","self.current.missing := credits")]:
            source.write_text(original.replace(before,after))
            run("build",success=False)
            assert artifact.read_bytes()==image
        project = work / "packed-fields"
        shutil.copytree(ROOT / "examples/packed-fields", project)
        run("build", "--release")
        check_packed_fields(json.loads((project / "tenet-artifact.json").read_bytes()))

        project = work / "proof-only"
        project.mkdir()
        contract = project / "cell.tenet"
        checks = project / "checks.tenet"
        wrapped = project / "wrappers.tenet"
        laws = project / "LAWS.tenet"
        proof = project / "PROOF.tenet"
        checks.write_text("import Base\n@spec\n# proof projection\n\ndef isolated(x: Word(256n)) -> Word(256n): x\n")
        wrapped.write_text("import Base\nimport ./checks.tenet as Q\n"
                           "def forwarded(x: Word(256n)) -> Word(256n): Q.isolated(x)\n")
        source = """import Base
import ./checks.tenet as Q
import ./wrappers.tenet as W
@spec def local_only(x: Word(256n)) -> Word(256n): x
contract Cell:
  state:
    value: U256
  init(n: U256):
    do Tx<Cell, Unit>:
      self.value := n
  entry put(n: U256):
    do Tx<Cell, Unit>:
      self.value := n
  view get() -> U256:
    self.value
"""
        contract.write_text(source)
        laws.write_text("""import Base
import ./cell.tenet as V
import ./wrappers.tenet as W
import Tenet.Surface as T
import Tenet.Numbers as N
law proof_projection:
  for +x: Word(256n)
  {V.local_only(W.forwarded(x)) == x : Word(256n)}
law empty_sum:
  {T.total(160n,None{}) == N.NZero{} : N.Num}
""")
        proof.write_text("import Base\nimport ./LAWS.tenet as L\n"
                         "def L.proof_projection(x): {==}\ndef L.empty_sum(): {==}\n")
        for flags in [(), ("--release",)]:
            run("build", *flags)
            artifact = project / "tenet-artifact.json"
            previous = artifact.read_bytes()
            result = json.loads(previous)
            assert result["manifest"]["unsafe"] == []
            paths = [Path(unquote(uri)).name for uri in result["sourceUris"]]
            for path in (checks, wrapped, contract, laws, proof):
                assert result["manifest"]["sourcesSha256"][paths.index(path.name)] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert "ALL PROOFS CHECK" in run("prove", "--verdict", "PROOF.tenet")
        for method, statement, marker in [
            ("get", source.replace("    self.value\n", "    local_only(self.value)\n"), "local_only"),
            ("get", source.replace("    self.value\n", "    W.forwarded(self.value)\n"), "isolated"),
            ("put", source.replace("self.value := n\n  view", "self.value := Q.isolated(n)\n  view"), "isolated"),
        ]:
            contract.write_text(statement)
            for flags in [(), ("--release", "--allow-unsafe")]:
                refusal = run("build", *flags, success=False)
                assert "reaches @spec" in refusal and method in refusal and marker in refusal, refusal
                assert artifact.read_bytes() == previous
        for expression in ("local_only(n)", "W.forwarded(n)"):
            contract.write_text(source.replace("self.value := n\n  entry", "self.value := " + expression + "\n  entry"))
            run("build", "--allow-unsafe", success=False)
            assert artifact.read_bytes() == previous
        contract.write_text(source)
        for bad in ["@spec\n", "@spec\n@unsafe\ndef ok(x: Nat) -> Nat: x\n",
                    "@spec def forbidden?(x: Nat) -> Nat: x\n", "@spec\ntype Thing is Data:\n  Thing{}\n"]:
            checks.write_text("import Base\n" + bad)
            assert "@spec requires a top-level definition" in run("build", success=False)
            assert artifact.read_bytes() == previous
        # The library's real fold is restricted even with no user markers and
        # when its result is passed to an ordinary helper that ignores it.
        checks.write_text("import Base\nimport Tenet.Surface as T\nimport Tenet.Numbers as N\n"
                          "def ignore(value: N.Num,x: Word(256n)) -> Word(256n): x\n"
                          "def isolated(x: Word(256n)) -> Word(256n): ignore(T.total(160n,None{}),x)\n")
        contract.write_text(source.replace("@spec def", "def").replace("    self.value\n", "    W.forwarded(self.value)\n"))
        for flags in [(), ("--allow-unsafe",)]:
            refusal = run("build", *flags, success=False)
            assert "reaches @spec" in refusal and "total" in refusal, refusal
            assert artifact.read_bytes() == previous

        project = work / "trust"
        equation_project(project)
        proof = project / "PROOF.tenet"
        laws = project / "LAWS.tenet"
        sources = project / "oracles.tenet"
        wrappers = project / "wrappers.tenet"
        sources.write_text("""import Base
def observations() -> IO(Unit):
  import "./foreign.js"
def audit() -> IO(Unit):
  import "./audit.c"
@unsafe
def diverges() -> Empty: diverges()
""")
        wrappers.write_text("""import Base
import ./oracles.tenet as O
def nested() -> IO(Unit): O.observations()
""")
        # An unrelated imported escape is outside the checked roots.
        clean = laws.read_text().replace("import Base", "import Base\nimport ./wrappers.tenet as W\nimport ./oracles.tenet as O")
        laws.write_text(clean)
        run("build")
        artifact = project / "tenet-artifact.json"
        accepted = artifact.read_bytes()
        assert json.loads(accepted)["manifest"]["unsafe"] == []
        law_text = clean + """
law observations_agree:
  {W.nested() == W.nested() : IO(Unit)}

law independent_effect:
  {O.audit() == O.audit() : IO(Unit)}

law proof_uses_effect:
  {0n == 0n : Nat}

law native_handle:
  for handle: File
  {0n == 0n : Nat}
"""
        laws.write_text(law_text)
        pf = proof.read_text().replace("import Base", "import Base\nimport ./wrappers.tenet as W") + """
def witness(act: IO(Unit)) -> {0n == 0n : Nat}: {==}
def Laws.observations_agree(): {==}
def Laws.independent_effect(): {==}
def Laws.proof_uses_effect(): witness(W.nested())
def Laws.native_handle(handle): {==}
"""
        proof.write_text(pf)
        for args in [("build",), ("build", "--release")]:
            text = run(*args, success=False)
            assert "--allow-unsafe" in text and "observations_agree" in text and "independent_effect" in text
            assert artifact.read_bytes() == accepted
        for args, kernels in [(("build", "--allow-unsafe"), ["silk"]),
                               (("build", "--release", "--allow-unsafe"), ["silk", "lean-bendtt"])]:
            run(*args)
            accepted = artifact.read_bytes()
            result = json.loads(accepted)
            ids = [unquote(uri) for uri in result["sourceUris"]]
            def index(name):
                return next(i for i, path in enumerate(ids) if Path(path).name == name)
            oracle, law = index("oracles.tenet"), index("LAWS.tenet")
            assert result["manifest"]["kernels"] == kernels
            assert result["manifest"]["unsafe"] == [
                {"kind": "axiom", "module": "Base", "name": "File",
                 "laws": [{"module": law, "name": "native_handle"}]},
                {"kind": "foreign", "module": oracle, "name": "audit",
                 "laws": [{"module": law, "name": "independent_effect"}]},
                {"kind": "foreign", "module": oracle, "name": "observations",
                 "laws": [{"module": law, "name": "observations_agree"}, {"module": law, "name": "proof_uses_effect"}]},
            ]
        contract = project / "math.tenet"
        original_contract = contract.read_text()
        contract.write_text(original_contract.replace("contract Math:", """@unsafe
def trusted_value(x: Word(256n)) -> Word(256n): x
contract Math:""") + """
  view exposed(x: U256) -> U256:
    trusted_value(x)
""")
        reason = run("build", success=False)
        assert '"name":"trusted_value","laws":[]' in reason
        sources.write_text(sources.read_text() + """
def identity?(n: Nat) -> Nat:
  match n:
    case 0n: 0n
    case 1n+p: 1n+identity(p)
def preserve?(~A: Data,x: A) -> A: x
""")
        wrappers.write_text(wrappers.read_text() + "\ndef indirect(n: Nat) -> Nat: O.preserve(Nat,O.identity(n))\n")
        laws.write_text(law_text + "\nlaw imported_body:\n  {W.indirect(3n) == 3n : Nat}\n")
        proof.write_text(pf + "\ndef Laws.imported_body(): {==}\n")
        declined = run("build", "--release", success=False)
        assert '"name":"identity"' in declined and '"name":"imported_body"' in declined
        for flags, kernels in [((), ["silk"]), (("--release",), ["silk", "lean-bendtt"])]:
            run("build", "--allow-unsafe", *flags)
            accepted = artifact.read_bytes()
            checked = json.loads(accepted)
            ids = [unquote(uri) for uri in checked["sourceUris"]]
            manifest = checked["manifest"]
            assert manifest["kernels"] == kernels
            annotations = sorted((item for item in manifest["unsafe"] if item["kind"] == "unsafe"),
                                 key=lambda item: item["name"])
            assert annotations == [
                {"kind":"unsafe","module":index("oracles.tenet"),"name":"identity",
                 "laws":[{"module":index("LAWS.tenet"),"name":"imported_body"}]},
                {"kind":"unsafe","module":index("oracles.tenet"),"name":"preserve",
                 "laws":[{"module":index("LAWS.tenet"),"name":"imported_body"}]},
                {"kind":"unsafe","module":index("math.tenet"),"name":"trusted_value","laws":[]},
            ]
            for path in (sources, wrappers, laws, proof, contract):
                assert manifest["sourcesSha256"][index(path.name)] == hashlib.sha256(path.read_bytes()).hexdigest()
        # A marked declaration with a foreign body has no transparent term to replay.
        sources.write_text(sources.read_text().replace("def observations()", "@unsafe\ndef observations()"))
        failure = run("build", "--allow-unsafe", "--release", success=False)
        assert "pinned exporter" in failure and "observations" in failure
        assert artifact.read_bytes() == accepted
        sources.write_text(sources.read_text().replace("@unsafe\ndef observations()", "def observations()"))
        # A change to the actual recursive body invalidates a concrete theorem.
        functions = sources.read_text()
        sources.write_text(functions.replace("1n+identity(p)", "identity(p)"))
        for flags in [(), ("--release",)]:
            run("build", "--allow-unsafe", *flags, success=False)
            assert artifact.read_bytes() == accepted
        sources.write_text(functions)
        contract.write_text(original_contract)
        # Ordinary declaration checking rejects recurrence without descent.
        laws.write_text(law_text + "\nlaw unsound:\n  {O.diverges() == O.diverges() : Empty}\n")
        proof.write_text(pf + "\ndef Laws.unsound(): {==}\n")
        for flags in [(), ("--release",)]:
            failure = run("build", "--allow-unsafe", *flags, success=False)
            assert "ordinary validation" in failure and "diverges" in failure, failure
            assert artifact.read_bytes() == accepted
        proof.write_text(pf)
        run("build", "--allow-unsafe", success=False)
        assert artifact.read_bytes() == accepted
        run("prove", "--allow-unsafe", "PROOF.tenet", success=False)
        # A direct prelude dependency has no project-local marker to trigger discovery.
        laws.write_text(EQUATION_LAW +
                        '\nlaw builtin_effect:\n  {IO.print("") == IO.print("") : IO(Unit)}\n')
        proof.write_text(EQUATION_PROOF +
                         "\ndef Laws.builtin_effect(): {==}\n")
        assert "--allow-unsafe" in run("build", success=False)
        assert artifact.read_bytes() == accepted
        run("build", "--allow-unsafe")
        builtin, = json.loads(artifact.read_bytes())["manifest"]["unsafe"]
        assert builtin["module"] == "Base" and builtin["kind"] == "foreign" and builtin["name"] == "IO.print"
        assert [law["name"] for law in builtin["laws"]] == ["builtin_effect"]

        # Replay the exported definition directly, then change its actual body.
        # Both kernels must reject the unchanged witness against that altered body.
        project = work / "promoted-kernel-book"
        project.mkdir()
        marked = ("import Base\n@unsafe\ndef negate(x: Bool) -> Bool: Bool.not(x)\n"
                  "def witness() -> {negate(False{}) == True{} : Bool}: {==}\n")
        (project / "module0.bend").write_text(marked)
        (project / "module0.bend.source").write_text(marked)
        (project / "module0.bend.roots").write_text("witness\n")
        (project / "trust-laws.json").write_text("[]")
        subprocess.run(["bun", ROOT / "tools/reference/upstream-trust.mjs", Path(os.environ["TENET_BEND"]) / "bend2/main.ts",
                        "./module0.bend", "allow"], cwd=project, check=True)
        book = project / "checked.bendtt"
        body = book.read_text()
        original = "negate : ∀x0 : Bool -> Bool =\n  λx0 => (Bool.not x0)"
        assert body.count(original) == 1
        for valid in (True, False):
            if not valid:
                book.write_text(body.replace(original, original.replace("(Bool.not x0)", "x0")))
            native = run("kernel", book.name, success=valid)
            official = subprocess.run([kernel, str(book)], cwd=project,
                                      text=True, capture_output=True)
            if valid:
                assert "ALL PROOFS CHECK" in native and official.stdout.strip() == "ALL PROOFS CHECK"
                assert official.returncode == 0
            else:
                assert "rejected witness" in native
                assert "SOME PROOFS FAIL" in official.stdout and "In witness:" in official.stdout
        assert (project / "module0.bend.source").read_text() == marked

        project = work / "constructor-events"
        shutil.copytree(ROOT / "examples/constructor-events",project)
        run("build","--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        check_constructor_events(json.loads(previous))
        path = project / "launch.tenet"
        original = path.read_text()
        for before, after in [("Proposed{owner,n,approved,digest,delta}","Proposed{owner,n,approved,delta,digest}"),
                              ("Tx.emit(Committed{cap,delta})","Tx.emit(Committed{cap,owner})"),
                              ("Tx.emit(LaunchComplete{})","Tx.send(owner,n)"),("+delta: I256","delta: I256"),
                              ("Tx.emit(Committed{cap,delta})\n      Tx.emit(LaunchComplete{})","Tx.emit(LaunchComplete{})\n      Tx.emit(Committed{cap,delta})")]:
            path.write_text(original.replace(before,after))
            run("build",success=False)
            assert artifact.read_bytes()==previous

        project = work / "guarded-init"
        shutil.copytree(ROOT / "examples/guarded-init",project)
        run("build","--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        guarded = json.loads(previous)
        check_guarded_init(guarded)
        check_maps(guarded, project, [
            "self.amount := requested",
            "accepted: U256.LE(requested,max) <- Tx.need(U256.check_le(requested,max), AboveLimit{requested,max})",
            "self.limit := max", "self.paid := Tx.value()",
        ])
        path = project / "cap.tenet"
        original = path.read_text()
        for before,after in [("requested,max","max,requested"),("check_le(requested,max)","check_le(max,requested)"),("AboveLimit{requested,max}","AboveLimit{max,requested}"),
                             ("+requested: U256","+requested: I256"),("+max: U256","max: U256"),
                             ("self.limit := max","Tx.send(Tx.caller(),max)"),("self.limit := max","Tx.emit(Unknown{max})")]:
            path.write_text(original.replace(before,after))
            run("build",success=False)
            assert artifact.read_bytes()==previous

        project = work / "typed-constructor"
        shutil.copytree(ROOT / "examples/typed-constructor", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_typed_constructor(native)
        check_maps(native, project, [
            "self.neighbor := True{}", "self.owner := who", "self.enabled := on",
            "self.bits := Bytes32.to_word(digest)", "self.signed := I256.to_word(offset)",
            "self.amount := n", "self.flag_word := Bool.to_word(on)",
        ])
        run("build", "--release")
        image = artifact.read_bytes()
        released = json.loads(image)
        assert released["bytecode"] == native["bytecode"]
        assert released["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        source = project / "main.tenet"
        original = source.read_text()
        for before, after in [
            ("self.owner := who", "self.owner := n"),
            ("self.enabled := on", "self.enabled := n"),
            ("Bytes32.to_word(digest)", "digest"),
            ("I256.to_word(offset)", "Bytes32.to_word(offset)"),
            ("self.amount := n", "self.amount := on"),
            ("unused: Bool", "unused: Bytes"),
            ("self.neighbor := True{}", "self.neighbor := on"),
            ("+on: Bool", "on: Bool"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "empty-constructor"
        project.mkdir()
        (project / "main.tenet").write_text("""import Base
contract DeployedFlag:
  init(unused: Bool):
    do Tx<DeployedFlag, Unit>:
      return Unit{}

  view one() -> U256:
    U256.one()
""")
        (project / "LAWS.tenet").write_text("""import Base
import ./main.tenet as V
law returns_one:
  {V.one() == Word.inc(256n,Word.zero(256n)) : Word(256n)}
""")
        (project / "PROOF.tenet").write_text("""import Base
import ./LAWS.tenet as L
def L.returns_one(): {==}
""")
        run("build", "--release")
        stateless = json.loads((project / "tenet-artifact.json").read_bytes())
        state, _, sender, tx, vm, _ = deploy_cancun(stateless, bytes(32))
        code = bytes.fromhex(stateless["bytecode"][2:])
        assert vm.apply_create_message(state, Message(500_000, b"", sender, 0, b"", code + (2).to_bytes(32, "big"),
                                                      create_address=bytes(20)), tx).is_error
        project = work / "packed-constructor"
        project.mkdir()
        source = project / "boot.tenet"
        original = """import Base
contract Boot:
  state:
    owner: Address
    enabled: Bool
    adjacent: Bool

  init():
    do Tx<Boot, Unit>:
      self.enabled := True{}
      self.adjacent := False{}

  view flag() -> Bool:
    self.enabled
"""
        source.write_text(original)
        (project / "LAWS.tenet").write_text("""import Base
import ./boot.tenet as V
law initialized:
  for +payment: Word(256n)
  {V.initial_state(payment) == V.Boot{Word.zero(160n),True{},False{}} : V.Boot}
""")
        (project / "PROOF.tenet").write_text("""import Base
import ./LAWS.tenet as L
def L.initialized(payment): {==}
""")
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        state, account, *_ = deploy_cancun(json.loads(image))
        assert state.get_storage(account, 0) == 1 << 160
        for before, after in [
            ("self.enabled := True{}", "self.enabled := U256.one()"),
            ("self.enabled := True{}", "self.enabled := False{}"),
            ("self.adjacent := False{}", "self.owner := U256.zero()"),
            ("view flag() -> Bool", "view flag() -> U256"),
            ("    self.enabled\n", "    self.owner\n"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image

        project = work / "multiplication"
        shutil.copytree(ROOT / "examples/multiplication", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_multiplication(json.loads(image))
        source = project / "product.tenet"
        original = source.read_text()
        for before, after in [
            ("U256.mul(a,b,fits)", "U256.mul(a,b)"),
            ("U256.mul(a,b,fits)", "U256.mul(a,a,fits)"),
            ("U256.MulFits(a,b)", "U256.Fits(a,b)"),
            ("U256.check_mul_fits(a,b)", "U256.check_fits(a,b)"),
            ("U256.check_mul_fits(a,b)", "U256.check_mul_fits(b,a)"),
            ("U256.mul(a,b,fits)", "U256.add(a,b,fits)"),
            ("a *? b", "a +? b"),
            ("self.total := U256.mul(a,b,fits)", "self.total := a * b"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "checked-add"
        shutil.copytree(ROOT / "examples/checked-add", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_addition(json.loads(image))
        source = project / "counter.tenet"
        original = source.read_text()
        for change in (("U256.add(old, delta, fits)", "U256.add(delta, delta, fits)"),
                       ("U256.check_fits(old, delta)", "U256.check_le(old, delta)"),
                       ("U256.add(old, delta, fits)", "U256.sub(delta, old, fits)"),
                       ("U256.div(self.count,d,nonzero)", "U256.div(d,self.count,nonzero)")):
            source.write_text(original.replace(*change))
            run("build", success=False)
            assert checked.read_bytes() == image
        project = work / "batch-payments"
        shutil.copytree(ROOT / "examples/batch-payments", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_batch(json.loads(image))
        source = project / "distributor.tenet"
        original = source.read_text()
        for changed in (original.replace("Tx.send(second, value)", "Tx.send(first, value)"),
                        original.replace("Tx.send(second, value)", "Tx.send(second, self.amount)")):
            source.write_text(changed)
            run("build", success=False)
            assert checked.read_bytes() == image
        project = work / "raw-replies"
        shutil.copytree(ROOT / "examples/raw-replies", project)
        run("build", "--release")
        source = project / "recorder.tenet"
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_raw_replies(json.loads(image))
        check_branch_raw_replies(json.loads(image))
        original = source.read_text()
        for altered in (
            original.replace("case Bad{reason}: U256.zero()", "case Good{reason}: U256.zero()"),
            original[:original.index("      marker:")],
            original.replace("case Bad{reason}: Bytes.length(reason)\n        self.observed", "case Good{reason}: Bytes.length(reason)\n        self.observed", 1),
            original.replace("marker: U256 <- match reply:\n          case Good{data}:", "self.observed := U256.zero()\n        marker: U256 <- match reply:\n          case Good{data}:", 1),
            original.replace("Bytes.word_or(data,U256.one())", "Bytes.word_or(data,U256.zero())", 1),
        ):
            source.write_text(altered)
            run("build", success=False)
            assert checked.read_bytes() == image
        project = work / "reply-helpers"
        shutil.copytree(ROOT / "examples/reply-helpers", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_reply_helpers(json.loads(image))
        source = project / "recorder.tenet"
        for changed in invalid_reply_helpers(source.read_text()):
            source.write_text(changed)
            run("build", success=False)
            assert checked.read_bytes() == image
        project = work / "flash-loan"
        shutil.copytree(ROOT / "examples/flash-loan", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_flash_loan(json.loads(image))
        source = project / "lender.tenet"
        source.write_text(source.read_text().replace("U256.LE(before, after)", "U256.LE(before, before)")
                          .replace("U256.check_le(before, after)", "U256.check_le(before, before)"))
        run("build", success=False)
        assert checked.read_bytes() == image
        project = work / "constructor"
        shutil.copytree(ROOT / "examples/constructor", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        built = json.loads(artifact.read_bytes())
        check_constructor(built, True)
        check_maps(built, project, [
            "self.first := start", "self.second := start", "self.second := end",
            "self.mask := 0x" + "ff" * 32, "self.paid := Tx.value()",
        ])
        source = project / "main.tenet"
        original = source.read_text()
        checked = artifact.read_bytes()
        source.write_text(original.replace("payable init", "init"))
        run("build", success=False)
        assert artifact.read_bytes() == checked
        source.write_text(original.replace("self.second := end", "self.second := start"))
        run("build", success=False)
        assert artifact.read_bytes() == checked

        # Changing payability changes the source receipt. Exercise the original
        # nonpayable ABI control with its own constructor state equation.
        source.write_text(original.replace("payable init", "init"))
        (project / "LAWS.tenet").write_text("""import Base
import ./main.tenet as V
law deployed_state:
  for +payment: Word(256n)
  for +a: Word(256n)
  for +b: Word(256n)
  {V.initial_state(payment,a,b) == V.Seed{a,b,payment,Word.not(256n,Word.zero(256n))} : V.Seed}
""")
        (project / "PROOF.tenet").write_text("import Base\nimport ./LAWS.tenet as L\ndef L.deployed_state(payment,a,b): {==}\n")
        run("build", "--release")
        check_constructor(json.loads(artifact.read_bytes()), False)
        project = work / "bit-layout"
        shutil.copytree(ROOT / "examples/bit-layout", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_bit_layout(native)
        run("build", "--release")
        image = artifact.read_bytes()
        assert json.loads(image)["deployedBytecode"] == native["deployedBytecode"]
        source = project / "layouts.tenet"
        layouts = source.read_text()
        for before, after in (
            ("WCon{third,WCon{first,WCon{second,tail}}}", "WCon{second,WCon{first,WCon{third,tail}}}"),
            ("Bool.xor(y,z)", "Bool.or(y,z)"),
        ):
            source.write_text(layouts.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "helpers"
        shutil.copytree(ROOT / "examples/helpers", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        check_helpers(json.loads(previous))
        operators = project / "word_ops.tenet"
        checked_operators = operators.read_text()
        original_bit = "WCon{bit,rest}: WCon{bit,Word.zero(255n)}"
        moved_bit = "WCon{first,WCon{second,tail}}: WCon{second,Word.zero(255n)}"
        operators.write_text(checked_operators.replace(original_bit, moved_bit))
        run("build")
        check_helpers(json.loads(artifact.read_bytes()), low_bit=lambda x: x >> 1 & 1)
        combined = "WCon{first,WCon{second,tail}}: WCon{Bool.xor(first,second),Word.zero(255n)}"
        operators.write_text(checked_operators.replace(original_bit, combined))
        run("build", "--release")
        combined_image = artifact.read_bytes()
        check_helpers(json.loads(combined_image), low_bit=lambda x: (x ^ (x >> 1)) & 1)
        # A data-dependent eliminator whose branches return different words
        # does not expose a word spine or pointwise Boolean circuit.
        unsupported = "WCon{first,WCon{second,tail}}: Bool.pick(Word(256n),first,Word.zero(256n),WCon{second,Word.zero(255n)})"
        operators.write_text(checked_operators.replace(original_bit, unsupported))
        run("prove", "--check-only", "PROOF.tenet")
        assert "could not be lowered" in run("build", success=False)
        assert artifact.read_bytes() == combined_image
        operators.write_text(checked_operators)
        run("build", "--release")
        assert artifact.read_bytes() == previous
        source = project / "main.tenet"
        original = source.read_text()
        for wrong in ("Ops.keep(Word(32n),x)", "Ops.keep(256n,x)", "Ops.keep(Word(256n))"):
            source.write_text(original.replace("Ops.keep(Word(256n),x)", wrong))
            run("build", success=False)
            assert artifact.read_bytes() == previous
        source.write_text(original.replace("Word.sub(256n,x,doubled)", "Word.add(256n,x,doubled)"))
        run("build", success=False)
        assert artifact.read_bytes() == previous
        source.write_text(original)
        literal = "0x" + "f" * 56 + "12345678"
        source.write_text(original.replace(literal, str(2**256)))
        run("build", success=False)
        assert artifact.read_bytes() == previous
        source.write_text(original)
        library = project / "word_ops.tenet"
        library.write_text(library.read_text().replace("a,Word.zero(256n)", "a,a"))
        run("build", success=False)
        assert artifact.read_bytes() == previous
        project = work / "tagged"
        shutil.copytree(ROOT / "examples/tagged", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_tagged(native)
        run("build", "--release")
        certified = artifact.read_bytes()
        assert json.loads(certified)["deployedBytecode"] == native["deployedBytecode"]
        source = project / "effects.tenet"
        original = source.read_text()
        for invalid in [
            original.replace("Word.add(256n,before,delta)", "Word.sub(256n,before,delta)"),
            original.replace("apply(operation(raise,a,b))", "operation(raise,a,b)"),
        ]:
            source.write_text(invalid)
            run("build", success=False)
            assert artifact.read_bytes() == certified
        source.write_text(original)
        source = project / "calc.tenet"
        original = source.read_text()
        for invalid in [
            original.replace("U256.lt(a,b)", "U256.eq(a,b)"),
            original.replace("Ops.evaluate(raise,a,b)", "Ops.evaluate(a,a,b)"),
            original.replace("      case Ops.Increase{before,delta}: U256.add_wrap(before,delta)\n", ""),
            original.replace("case Ops.Increase{before,delta}", "case Ops.Invert{before}"),
            original.replace("case Ops.Increase{before,delta}", "case Ops.Increase{before,before}"),
            original.replace("case Ops.Invert{before}", "case Ops.Invert{before,extra}"),
            original.replace("U256.not(before)", "delta"),
            original.replace("U256.add_wrap(before,delta)", "U256.sub_wrap(before,delta)"),
        ]:
            source.write_text(invalid)
            run("build", success=False)
            assert artifact.read_bytes() == certified
        project = work / "signed"
        shutil.copytree(ROOT / "examples/signed", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_signed(native)
        run("build", "--release")
        image = artifact.read_bytes()
        assert json.loads(image)["deployedBytecode"] == native["deployedBytecode"]
        source = project / "order.tenet"
        original = source.read_text()
        for before, after in [
            ("self.saved := I256.to_word(value)", "self.saved := value"),
            ("I256.from_word(self.saved)", "I256.to_word(self.saved)"),
            ("I256.from_word(self.saved)", "I256.to_word(Bytes32.from_word(self.saved))"),
            ("I256.lt(x,y)", "U256.lt(x,y)"),
            ("I256.gt(x,y)", "I256.gt(x,I256.to_word(y))"),
            ("I256.gt(x,y)", "I256.lt(x,y)"),
            ("view bits(value: I256)", "view bits(value: Bytes32)"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "bool"
        shutil.copytree(ROOT / "examples/bool", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_bool(native)
        run("build", "--release")
        image = artifact.read_bytes()
        released = json.loads(image)
        assert released["deployedBytecode"] == native["deployedBytecode"]
        assert released["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        source = project / "flags.tenet"
        original = source.read_text()
        for before, after in [
            ("Bool.to_word(flag)", "flag"),
            ("Bool.to_word(flag)", "Bool.to_word(U256.one())"),
            ("    flag\n", "    U256.one()\n"),
            ("    flag\n", "    True{}\n"),
            ("    if flag:", "    if self.stored:"),
            ("case False{}: self.stored", "case True{}: self.stored"),
            ("      case False{}: self.stored\n", ""),
            ("match U256.lt(left,right):", "match U256.add_wrap(left,right):"),
            ("      False{}", "      U256.zero()"),
            ("Bool.to_word(flag)", "Bytes32.to_word(flag)"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "checked-send"
        shutil.copytree(ROOT / "examples/checked-send", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_kernel_send(json.loads(image))
        source = project / "wallet.tenet"
        original = source.read_text()
        for before, after in (("Tx.send(target, prior)", "Tx.send(target, self.marker)"),
                              ("U256.sub_wrap(self.marker, prior)", "U256.sub_wrap(prior, prior)")):
            source.write_text(original.replace(before, after, 1))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "event-history"
        shutil.copytree(ROOT / "examples/event-history", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        check_event_history(json.loads(image))
        source = project / "journal.tenet"
        original = source.read_text()
        for before, after in (("Changed{before, self.value", "Changed{delta, self.value"),
                              ("      Tx.emit(Checkpoint{})\n", "")):
            source.write_text(original.replace(before, after, 1))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "typed-events"
        shutil.copytree(ROOT / "examples/typed-events", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_typed_events(native)
        run("build", "--release")
        image = artifact.read_bytes()
        assert json.loads(image)["deployedBytecode"] == native["deployedBytecode"]
        source = project / "observations.tenet"
        original = source.read_text()
        for old, new in (
            ("Tx.emit(Indexed{enabled, delta, tag})", "Tx.emit(Indexed{Bool.to_word(enabled), delta, tag})"),
            ("Tx.emit(Recorded{enabled, delta, tag})", "Tx.emit(Recorded{enabled, tag, delta})"),
            ("Refused{enabled, delta, tag}", "Refused{enabled, tag, delta}"),
            ("Refused{enabled, delta, tag}", "Refused{amount, delta, tag}"),
        ):
            source.write_text(original.replace(old,new))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "bytes32"
        shutil.copytree(ROOT / "examples/bytes32", project)
        run("build")
        artifact = project / "tenet-artifact.json"
        native = json.loads(artifact.read_bytes())
        check_bytes32(native)
        run("build", "--release")
        image = artifact.read_bytes()
        released = json.loads(image)
        assert released["deployedBytecode"] == native["deployedBytecode"]
        assert released["manifest"]["kernels"] == ["silk", "lean-bendtt"]
        source = project / "digest.tenet"
        original = source.read_text()
        for before, after in [
            ("self.seed := Bytes32.to_word(value)", "self.seed := value"),
            ("Bytes32.from_word(self.seed)", "Bytes32.from_word(U256.one())"),
            ("Bytes32.from_word(self.seed)", "self.seed"),
            ("Bytes32.to_word(value), delta", "value, delta"),
            ("Bytes32.to_word(value), delta", "Bytes32.to_word(delta), delta"),
            ("Bytes32.from_word(self.seed)", "Bytes32.from_word(Tx.caller())"),
            ("view echo(value: Bytes32) -> Bytes32", "view echo(value: Bytes32) -> U256"),
            ("Bytes32.to_word(value), delta", "I256.to_word(value), delta"),
        ]:
            source.write_text(original.replace(before, after))
            run("build", success=False)
            assert artifact.read_bytes() == image
        project = work / "bytes"
        shutil.copytree(ROOT / "examples/bytes", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_bytes(json.loads(image))
        source = project / "packet.tenet"
        original = source.read_text()
        source.write_text(original.replace("Tx.keccak(data)", "Tx.keccak(self.count)"))
        run("build", success=False)
        assert checked.read_bytes() == image
        source.write_text(original)
        source.write_text(source.read_text().replace("    second\n", "    first\n"))
        run("build", success=False)
        assert checked.read_bytes() == image
        project = work / "precompiles"
        shutil.copytree(ROOT / "examples/precompiles", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_precompile_views(json.loads(image))
        source = project / "crypto.tenet"
        source.write_text(source.read_text().replace("Tx.identity(data)", "Tx.identity(first)"))
        run("build", success=False)
        assert checked.read_bytes() == image
        project = work / "bytes-interface"
        shutil.copytree(ROOT / "examples/bytes-interface", project)
        run("build", "--release")
        check_bytes_interface(json.loads((project / "tenet-artifact.json").read_bytes()))
        project = work / "composed-calls"
        shutil.copytree(ROOT / "examples/composed-calls", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        image = checked.read_bytes()
        check_composed(json.loads(image))
        source = project / "router.tenet"
        src = source.read_text()
        source.write_text(src.replace("Tx.ask(Oracle.quote(), oracle)", "Tx.ask(Oracle.quote(), recipient)"))
        run("build", success=False)
        assert checked.read_bytes() == image
        project = work / "interfaces"
        shutil.copytree(ROOT / "examples/interfaces", project)
        run("build", "--release")
        checked = project / "tenet-artifact.json"
        check_interfaces(json.loads(checked.read_bytes()))
        source = project / "oracle.tenet"
        original = source.read_text()
        for old, new in (("flag: Bool <- Tx.ask", "flag: U256 <- Tx.ask"),
                         ("d: I256 <- Tx.ask", "d: Bytes32 <- Tx.ask")):
            source.write_text(original.replace(old, new))
            run("build", success=False)
        for wrong_call in ("Oracle.record(Bool.to_word(flag),delta,digest)",
                           "Oracle.record(flag,digest,delta)"):
            source.write_text(original.replace("Oracle.record(flag,delta,digest)", wrong_call))
            run("build", success=False)
        source.write_text(original.replace("self.last := quote", "self.last := amount"))
        run("build", success=False)
        source.write_text(original.replace("Tx.call(Oracle.route(amount), oracle, U256.zero())", "Tx.ask(Oracle.route(amount), oracle)"))
        run("build", success=False)
        project = work / "continuation"
        shutil.copytree(ROOT / "examples/continuation", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        previous = artifact.read_bytes()
        check_continuation(json.loads(previous))
        source = project / "counter.tenet"
        source.write_text(source.read_text().replace("U256.add_wrap(self.count, saved)", "U256.add_wrap(saved, saved)"))
        run("build", success=False)
        assert artifact.read_bytes() == previous
        project = work / "frame-context"
        shutil.copytree(ROOT / "examples/frame-context", project)
        run("build", "--release")
        check_frame_context(json.loads((project / "tenet-artifact.json").read_bytes()))
        project = work / "indicator"
        shutil.copytree(ROOT / "examples/indicator", project)
        run("build", "--release")
        artifact = project / "tenet-artifact.json"
        image = artifact.read_bytes()
        recorded = json.loads(image)["manifest"]["laws"]
        text = (project / "LAWS.tenet").read_bytes()
        assert len(recorded) == 2
        for law in recorded:
            assert hashlib.sha256(text[law["start"]:law["end"]]).hexdigest() == law["sha256"]
        source = project / "indicator.tenet"
        source.write_text(source.read_text().replace("U256.zero()", "U256.one()"))
        run("build", success=False)
        assert artifact.read_bytes() == image
        original = (ROOT / "examples/indicator/indicator.tenet").read_text()
        source = project / "indicator.tenet"
        source.write_text(original.replace("  entry clear():",
            "  init():\n    do Tx<Indicator, Unit>:\n      self.light := U256.one()\n\n  entry clear():"))
        assert "init" in run("build", success=False)
        assert artifact.read_bytes() == image
    print("CLI passed proof, export, reproducible build, Cancun execution, and refusal checks")


if __name__ == "__main__":
    main()
