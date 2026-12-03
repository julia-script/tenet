"""Attach read-only observers to a temporary checkout of the original fixture generator."""

from pathlib import Path
import subprocess

BASE = "cbff6f4819683cc09c234c4da162cd44449eee32"
HERE = Path(__file__).resolve().parent


def instrument(tree):
    if subprocess.check_output(["git", "-C", tree, "rev-parse", "HEAD"], text=True).strip() != BASE:
        raise ValueError("record from the pinned generator checkout")
    if subprocess.check_output(["git", "-C", tree, "status", "--porcelain", "--", "src"]):
        raise ValueError("record from an unmodified generator checkout")

    def patch(file, edits, append=""):
        path = tree / "src" / (file + ".silk")
        source = path.read_text()
        for old, new in edits:
            if source.count(old) != 1:
                raise ValueError(f"{path}: unknown observer location {old!r}")
            source = source.replace(old, new)
        path.write_text(source + append)

    edits = [
        (
            "import frame_script as Script",
            "import frame_script as Script\nimport silk.collections.bytes { Bytes }\nimport decimal as AnchorDecimal\nimport console as AnchorConsole",
        )
    ]
    for line, replies in [
        ("&mut fuel,replies,plan.asSlice(),false,0,Meter.make(false,0),initial,&[],false)", "replies"),
        (
            "&mut fuel,replies.asSlice(),plan,true,0,Meter.make(false,0),initial,&[],false)",
            "replies.asSlice()",
        ),
        ("&mut fuel,&[],plan,true,0,Meter.make(false,0),initial,&[],true)", "&[]"),
    ]:
        expression = "run frame(code,calldata,initial,transient,ctx," + line
        edits.append(
            (
                "return " + expression,
                "let result="
                + expression
                + "\n  run anchorFrame(code,calldata,initial,transient,ctx,"
                + replies
                + ",&result)\n  return move result",
            )
        )
    patch("machine", edits, (HERE / "probe.silk.inc").read_text())
    patch(
        "artifact",
        [
            ("import decimal { number }", "import decimal { number }\nimport console as AnchorConsole"),
            (
                "if fault!=VmError.WriteInStaticFrame || !view.mutates {fail BackendError.OutcomeMismatch}",
                "if fault!=VmError.WriteInStaticFrame || !view.mutates {fail BackendError.OutcomeMismatch}\n            run VM.anchorStaticFault(code,calldata.asSlice(),slots.asSlice(),transient.asSlice(),&readOnly)",
            ),
            (
                "  let code = run runtime(contract)",
                '  run VM.anchorTag(b"prepare",0,0)\n  let code = run runtime(contract)',
            ),
            (
                "  while which < 4 {",
                '  while which < 4 {\n    run VM.anchorTag(b"testMethod",index,which)',
            ),
            (
                "    if index==0 && which==1 &&",
                '    run VM.anchorKeys(hashes.asSlice())\n    let mut stateText=run Bytes.copy(b"TENET_LITERAL ")\n    run stateLiteral(&mut stateText,contract,hashes.asSlice(),slots.asSlice(),transient.asSlice())\n    run stateText.append(b"\\n")\n    drop run Effect.result(AnchorConsole.write(stateText.asSlice(),false))\n    if index==0 && which==1 &&',
            ),
        ],
    )
    patch(
        "model_cases",
        [
            ("import decimal { number }", "import decimal { number }\nimport console as AnchorConsole"),
            (
                "  let original=run Pipeline.project",
                "  run VM.anchorSchedule(replies,spans,children)\n  run anchorClosed(book,&mut c.*,state)\n  let original=run Pipeline.project",
            ),
            (
                "  let mut sampledCallback=false",
                '  run VM.anchorTag(b"modelDispatch",0,0)\n  let mut sampledCallback=false',
            ),
            (
                "    ctx.value=if method.payable",
                '    run VM.anchorTag(b"modelCases",i,0)\n    ctx.value=if method.payable',
            ),
        ],
        (HERE / "closed-state.silk.inc").read_text(),
    )
    patch(
        "projection",
        [
            ("import machine { Slot }", "import machine as Probe { Slot, MapHash }"),
            (
                "      let addressed = keyedSlot(branch.base, branch.key)",
                "      let addressed = keyedSlot(branch.base, branch.key)\n      run Probe.anchorKeys(&[MapHash{key:branch.key,base:branch.base,digest:addressed}])",
            ),
        ],
    )


if __name__ == "__main__":
    import sys

    instrument(Path(sys.argv[1]))
