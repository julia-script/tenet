"""Recover actual call instructions from the frozen parent code during an independent Cancun replay."""
import runpy
import sys


def recover(path, corpus, tools):
    sys.path.insert(0, str(tools.resolve()))
    from anchor_observations import Corpus
    replay = runpy.run_path(str(tools / "replay-anchors"))["replay"]

    class Observed(Corpus):
        def __init__(self, *args):
            super().__init__(*args)
            self.instructions = {}

        def wrap(self, kind, invoke, state, msg, tx, parent):
            if not self.frames or parent is None or (self.active and self.active[-1] is msg):
                return super().wrap(kind, invoke, state, msg, tx, parent)
            children = self.frames[-1]["children"]
            index = len(children)
            pc = parent.code.program_counter - 1
            op = parent.msg.code[pc]
            result = super().wrap(kind, invoke, state, msg, tx, parent)
            self.instructions[id(children[index])] = op
            return result

    def classify(data, index, observed, oracle):
        # replay has already compared the complete observed receipt to the original.
        def visit(saved, actual):
            for child, frame in zip(saved["children"], actual["children"], strict=True):
                opcode = oracle.instructions[id(frame)]
                if child["kind"] == "call":
                    if opcode not in (0xf1, 0xfa):
                        raise ValueError(f"unsupported external instruction {opcode:#x}")
                    query = opcode == 0xfa
                    if query != (not child["transfer_value"]) or (query and not child["static"]):
                        raise ValueError("call instruction disagrees with the child's Cancun message")
                    child["kind"] = "staticcall" if query else "call"
                elif opcode not in (0xf0, 0xf5):
                    raise ValueError("unrecognized creation instruction")
                visit(child, frame)
        visit(corpus["cases"][index], observed)
        oracle.instructions.clear()

    replay(path, observer=Observed, check_extra=classify)
