"""Turn independent Cancun frame observations into a Bend comparison book."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile


def cons(items):
    tail = "Nil{}"
    for item in reversed(items):
        tail = f"Con{{{item},{tail}}}"
    return tail


def word(n, width=256):
    if n == 0:
        return f"Word.zero({width}n)"
    if n.bit_length() > 32:
        chunks = [int.from_bytes(n.to_bytes(32, "big")[i:i + 4], "big") for i in range(0, 32, 4)]
        wide = "B.topic(" + ",".join(map(str, chunks)) + ")"
        return wide if width == 256 else f"N.Word.low({width}n,V.num({wide}))"
    return f"N.Word.low({width}n,N.Word.num(32n,B.bits({n})))"


def blob(data):
    # Reuse the reference byte packer for each four-byte chunk.
    tail = cons([word(n, 8) for n in data[len(data) // 4 * 4:]])
    for offset in reversed(range(0, len(data) - 3, 4)):
        tail = f"B.u32_bytes({int.from_bytes(data[offset:offset + 4], 'big')},{tail})"
    return tail


def address(raw):
    return word(int.from_bytes(raw, "big"), 160)


def account(state, generated):
    owed, slots, balance = state
    ledger = "None{}"
    for who, amount in slots.items():
        if amount:
            if generated:
                ledger = f"G.map_put({ledger},{address(who)},{word(amount)})"
            else:
                ledger = f"V.write({ledger},{address(who)},V.num({word(amount)}))"
    return ("G" if generated else "V") + f".Vault{{{word(owed)},{ledger}}}"


class Comparison:
    def __init__(self, model=None):
        self.model = model
        self.goals = []

    def record(self, who, data, value, static, before, after, result, calls):
        generated = self.model is not None
        state_type = "G.Vault" if generated else "V.Vault"
        entry = "G.entry" if generated else "B.entry"
        setup = []
        def bind(name, term, annotation=""):
            annotation = f" : {annotation}" if annotation else ""
            setup.append(f"  +{name}{annotation} = {term}")
            return name

        original = bind("initial", account(before, generated), state_type)
        prior = bind("prior", word(before[2]))
        credited = bind("credited", word(before[2] + value))
        env = bind("env", f"C.Env{{{address(who)},{word(value)},{word(0)},{word(1)},{address(bytes(20))},"
                   + f"{word(1)},{'True' if static else 'False'}{{}}}}", "C.Env")
        tree = bind("tree", f"{entry}({original},{credited},{env},{blob(data)})")
        assert len(result.children) <= 1
        reply = "F.Good{Nil{}}"
        if result.children:
            child = result.children[0]
            reply = f"F.{'Bad' if child.is_error else 'Good'}{{{blob(child.output)}}}"
        # A vault frame has at most a payment, a log, and a return. Exhausting
        # fuel produces a distinct constructor and fails the comparison.
        bind("actual", f"O.collect({state_type},4n,{tree},{original},{prior},{credited},{reply})")
        logs = [f"F.Log{{{cons([word(n) for n in topics])},{blob(payload)}}}"
                for _, topics, payload in result.get_log_entries()]
        payments = [f"O.Payment{{{address(to)},{word(pay)},{blob(payload)},{account(state, generated)},{word(state[2])}}}"
                    for to, pay, payload, state in calls]
        expected = (f"O.Snapshot{{{'False' if result.is_error else 'True'}{{}},{blob(result.output)},"
                    f"{account(after, generated)},{word(after[2])},{cons(logs)},{cons(payments)}}}")
        # Keep both expressions transparent and tie the equality to the
        # independently recorded account, events, and call-time observations.
        idx = len(self.goals)
        setup[-1] = "  " + setup[-1].split(" = ", 1)[1]
        setup = [line.replace("+tree =", "tree =") for line in setup]
        self.goals.append(f"def actual{idx}() -> O.Snapshot<{state_type}>:\n" + "\n".join(setup) +
                          f"\n\ndef case{idx}() -> {{actual{idx}() == {expected} : O.Snapshot<{state_type}>}}:\n  {{==}}\n")

    def verify(self, root):
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch)
            shutil.copytree(root / "base", target / "base")
            extra_import = ""
            if self.model is not None:
                (target / "base/generated.bend").write_bytes(self.model)
                for source in (target / "base").glob("*.tenet"):
                    shutil.copyfile(source, source.with_suffix(".bend"))
                extra_import = "import ./base/generated.bend as G\n"
            book = target / "comparison.bend"
            book.write_text("import Base\nimport ./base/vault.bend as V\nimport ./base/vault_abi.bend as B\n"
                            "import ./base/vault_observe.bend as O\nimport ./base/numbers.bend as N\n"
                            "import ./base/chain.bend as C\nimport ./base/trace.bend as F\n" + extra_import + "\n" +
                            "\n".join(self.goals))
            subprocess.run(["bun", Path(os.environ["TENET_BEND"]) / "bend2/main.ts", book, "--verdict"], check=True)
        print(f"BendTT confirmed {len(self.goals)} independent Cancun frame observations")
