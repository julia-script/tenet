"""Compare build manifest claims to definitions in an independently exported kernel book."""
import hashlib
import re


def verify_executions(artifact, book, sources, expected, receipt_table="view.checked"):
    digest = lambda data: hashlib.sha256(data).hexdigest()
    assert artifact["manifest"]["checkedBookSha256"] == digest(book)
    definitions = {
        name: (signature, body)
        for name, signature, body in re.findall(
            r"^(?:opaque )?(\S+) : (.+) =\n  (.+)$", book.decode(), re.M
        )
    }
    rows = artifact["manifest"]["executionTheorems"]
    assert len(rows) == len(expected)
    assert {row["name"].split("_3a_")[-1] for row in rows} == set(expected)
    for row in rows:
        root = row["name"]
        family, selected = expected[root.split("_3a_")[-1]]
        assert row["family"] == family
        signature, instance = definitions[root]
        assert row["statement"] == signature == definitions[instance][0]
        assert [law["name"].split("_3a_")[-1] for law in row["laws"]] == selected
        for law in row["laws"]:
            section = sources[law["module"]][law["start"]:law["end"]]
            law_hash = {
                "module": law["module"], "start": law["start"], "end": law["end"],
                "sha256": digest(section),
            }
            assert law_hash in artifact["manifest"]["laws"]
            assert section.startswith({"observations": b"invariant ", "transitions": b"transition ",
                                       "receipts": b"ensures ", "guard": b"guard "}[family])
            declaration = definitions[law["name"]]
            assert law["statement"] == declaration[0]
            if family != "receipts":
                assert law["predicate"] == declaration[1]
        args = row["arguments"]
        for index, arg in enumerate(args):
            assert arg["name"] == f"{instance}.arg{index}"
            assert (arg["type"], arg["value"]) == definitions[arg["name"]]
        args = {arg["role"]: arg for arg in args}
        assert args["initializer"]["value"].endswith("_3a_init")
        assert args["entry"]["value"].endswith("_3a_observed__entry")
        assert "chain_3a_InitRule" in args["initRule"]["type"]
        assert "chain_3a_StepRule" in args["stepRule"]["type"]
        assert "chain_3a_GiftRule" in args["giftRule"]["type"]
        assert row["giftRuleDefinition"] == definitions["chain_3a_GiftRule"][1]
        assert "numbers_3a_U256.Fits" in row["giftRuleDefinition"]
        params = {p["name"]: p["type"] for p in row["binders"]}
        assert "chain_3a_Valid" in params["created"] and args["initializer"]["name"] in params["created"]
        for level, p in enumerate(row["binders"]):
            assert re.search(rf"∀[-+]?_v_*{level}:{re.escape(p['type'])} -> ", signature)
        if family == "observations":
            assert len(params) == 12 and "Located" in params["located"]
        else:
            assert len(params) == 16 and "chain_3a_Valid" in params["intervening"]
            assert "numbers_3a_U256.Fits" in params["fits"] and "numbers_3a_U256.Fits" in params["canEnter"]
            if family == "transitions":
                assert args["transitionRule"]["value"].endswith(".moves." + selected[0])
            elif family == "guard":
                assert args["guardRule"]["value"].endswith(".guards." + selected[0])
            else:
                assert receipt_table in args["receiptRule"]["value"]
