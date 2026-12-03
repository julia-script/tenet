#!/usr/bin/env python3
"""Prove the frozen approval law for all raw calls and check its recorded OpenZeppelin transactions."""
import argparse
import gzip
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
FROZEN = ROOT / "spike/s2/contracts/erc20"
sys.path.insert(0, str(TOOLS))
from frozen_receipts import check

anchor = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
short_string = runpy.run_path(str(TOOLS / "erc20/check.py"))["short_string"]
word, data, apply = (anchor[name] for name in ("word", "data", "applications"))


def approval_cases(corpus, file):
    mapping = {2: 1, 3: 2}
    paths = anchor["mapping_paths"](corpus, mapping, {2: 0, 3: 1})
    constants = {3: short_string("My Token"), 4: short_string("MTKN")}
    pool = anchor["BytePool"]()
    assertions, labels = [], []
    cases, _ = anchor["subject_frames"](corpus)
    for index, case in enumerate(cases):
        if case["kind"] == "create":
            continue
        payload = anchor["blob"](corpus, case["data"])
        if payload[:4] != bytes.fromhex("095ea7b3") or len(payload) < 68 or any(payload[4:16]):
            continue
        entered = anchor["state"](corpus, case["at_entry"], case["address"])
        env = case["environment"]
        code = anchor["blob"](corpus, entered["code"]) if entered.get("code") else b""
        state_type = "module1_3a_Token"
        state = anchor["source_state"](state_type, 4, entered, mapping, paths, corpus.get("storageLayout"),
                                       constants, corpus["projectedScalars"], code)
        frame = data("chain_3a_Env", word(int(case["sender"], 16), 160), word(anchor["integer"](case, "value"), 256),
                     word(anchor["integer"](env, "timestamp"), 256), word(anchor["integer"](env, "block"), 256),
                     word(int(case["address"], 16), 160), word(anchor["integer"](env, "chain"), 256),
                     data("True" if case["static"] else "False"))
        balance = word(anchor["integer"](entered, "balance"), 256)
        spender = word(int.from_bytes(payload[4:36], "big"), 160)
        amount = word(int.from_bytes(payload[36:68], "big"), 256)
        # Keep the observed values shared in the two expressions checked for equality.
        key = f"Approval{index}"
        captures = [(key + "State", state_type, state), (key + "Env", "chain_3a_Env", frame),
                    (key + "Balance", "numbers_3a_U256", balance), (key + "Spender", "trace_3a_Address", spender),
                    (key + "Amount", "numbers_3a_U256", amount)]
        assertions.extend(f"{name} : {ty} = {value}" for name, ty, value in captures)
        state, frame, balance, spender, amount = [name for name, _, _ in captures]
        call = apply("module1_3a_observed__entry", state, balance, frame, pool.bytes(payload))
        receipt = apply("answer.approve", "+" + spender, "+" + amount, frame, state, balance)
        prediction = apply("terminal__receipts_3a_tree", "-" + state_type, receipt)
        assertions.append(f"{key} : {{{call} == {prediction} : (trace_3a_Run -{state_type})}} = {{==}}")
        labels.append(corpus["labels"][index])
    assert set(labels) == {"invalid spender", "approve finite", "approve infinite", "static approval"}, labels
    with file.open("a") as out:
        out.write("\n")
        pool.flush(out)
        out.write("\n" + "\n\n".join(assertions) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenet", type=Path, required=True)
    tool = parser.parse_args().tenet.resolve()
    verifier = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    corpus = json.loads(gzip.decompress((TOOLS / "erc20/openzeppelin.json.gz").read_bytes()))
    invalid_spender = f"Approval{corpus['labels'].index('invalid spender')}".encode()
    text = (FROZEN / "LAWS.tenet").read_text()
    approval = (text[:text.index("invariant ")] +
                text[text.index("cases nonpayable(ctx):"):text.index("cases receiver(dst):")] +
                text[text.index("ensures T.Token.approve("):text.index("ensures T.Token.mint(")])
    proof = (TOOLS / "erc20/approval.tenet.inc").read_text()
    check(tool, FROZEN / "token.tenet", approval + "\n" + proof, ("approve",), [
        ("T.ERC20InvalidSpender{spender}", "T.ERC20InvalidApprover{spender}", "model"),
        ("[T.Approval{ctx.caller,spender,n}]", "[T.Approval{spender,ctx.caller,n}]", "model"),
        ("s.allowances.set2(ctx.caller,spender,n)", "s.allowances.set2(spender,ctx.caller,n)", "model"),
    ])
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)
        env = {"HOME": temp, "PATH": "/nonexistent", "TENET_BENDTT": verifier}
        shutil.copy(FROZEN / "token.tenet", project)
        wrong = approval.replace("ERC20InvalidSpender{spender}", "ERC20InvalidApprover{spender}")
        assert wrong != approval
        for source in (approval, wrong):
            (project / "LAWS.tenet").write_text(source)
            file = project / "approval.bendtt"
            subprocess.run([tool, "laws", "--core", "token.tenet", "-o", file], env=env, cwd=project,
                           stdout=subprocess.DEVNULL, check=True)
            assert "ensures.approve_7e_statement :" in file.read_text()
            approval_cases(corpus, file)
            for kernel in ([tool, "kernel", "--native", file], [verifier, file]):
                result = subprocess.run(kernel, cwd=project, env=env, capture_output=True)
                assert (result.returncode == 0) == (source == approval), result
                if source == wrong:
                    assert invalid_spender in result.stdout + result.stderr, result
    print("Both kernels proved the frozen approval receipt for every selected raw call and checked all four recorded OpenZeppelin cases.")


if __name__ == "__main__":
    main()
