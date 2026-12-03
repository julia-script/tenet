"""Produce kernel proofs of long SHA-256 receipts one compression at a time.

All intermediate values are untrusted witnesses. Each compression is compared
with the actual source Base, and ordinary equality elimination connects those
blocks to the original public entry and its entire frozen receipt.
"""

import hashlib
from pathlib import Path
import re

from uniform_words import applications as app, data, natural, word

BYTES = "trace_3a_Bytes"
STATE = "sha256_3a_State"
HASH = "precompile__calls_3a_sha"
REFL = "{==}"


def equality(left, right, ty):
    return f"{{{left} == {right} : {ty}}}"


def rewrite(proof, body, motive):
    return f"%{proof}:hole,evidence => {motive}; {body}"


def join(rule, a, b, c, first, second):
    return app(rule, "-" + a, "-" + b, "-" + c, first, second)


class Certificate:
    def __init__(self):
        self.declarations = []

    def define(self, name, ty, body):
        self.declarations.append(f"{name} : {ty} = {body}\n")
        return name

    def lemma(self, name, binders, ty, body):
        for binder, domain in reversed(binders):
            ty = f"∀{binder}:{domain} -> {ty}"
            body = f"λ{binder} => {body}"
        return self.define(name, ty, body)

    def transitivity(self, name, ty):
        return self.lemma(
            name,
            [
                ("-a", ty),
                ("-b", ty),
                ("-c", ty),
                ("ab", equality("a", "b", ty)),
                ("bc", equality("b", "c", ty)),
            ],
            equality("a", "c", ty),
            rewrite("bc", "ab", equality("a", "hole", ty)),
        )


def rotate(value, count):
    return ((value >> count) | (value << (32 - count))) & 0xFFFFFFFF


def compress(initial, block, constants):
    words = [int.from_bytes(block[i : i + 4], "big") for i in range(0, 64, 4)]
    for i in range(16, 64):
        a, b = words[i - 15], words[i - 2]
        small0 = rotate(a, 7) ^ rotate(a, 18) ^ (a >> 3)
        small1 = rotate(b, 17) ^ rotate(b, 19) ^ (b >> 10)
        words.append((words[i - 16] + small0 + words[i - 7] + small1) & 0xFFFFFFFF)
    a, b, c, d, e, f, g, h = initial
    for constant, value in zip(constants, words, strict=True):
        choice = (e & f) ^ (~e & g)
        majority = (a & b) ^ (a & c) ^ (b & c)
        first = h + (rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)) + choice + constant + value
        second = (rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)) + majority
        a, b, c, d, e, f, g, h = (first + second) & 0xFFFFFFFF, a, b, c, (d + first) & 0xFFFFFFFF, e, f, g
    return [(old + new) & 0xFFFFFFFF for old, new in zip(initial, [a, b, c, d, e, f, g, h], strict=True)]


def remaining(count, payload, state):
    return app("sha256_3a_blocks", count, payload, "+" + state)


def compressed(state, payload):
    window = app("sha256_3a_input__window", "+" + payload)
    rounds = app("sha256_3a_rounds", "sha256_3a_constants", window, state)
    return app("sha256_3a_combine", state, rounds)


OCTET = "-" + app("Word", natural(8))


def drop_block(payload):
    return app("List.drop", "-.Q2", OCTET, payload, natural(64))


def digest_blocks(cert, payload, buffers):
    source = (Path(__file__).resolve().parents[1] / "base/sha256.tenet").read_text()
    constants = [
        int(x)
        for x in re.findall(r"Con\{(\d+),", source.split("def constants()")[1].split("def initial()")[0])
    ]
    state = [
        int(x)
        for x in re.findall(r"octets\((\d+)\)", source.split("def initial()")[1].split("def combine")[0])
    ]
    padded = payload + b"\x80" + bytes((55 - len(payload)) % 64) + (8 * len(payload)).to_bytes(8, "big")
    count = len(padded) // 64
    chunks = [buffers.bytes(padded[i * 64 :]) for i in range(count + 1)]
    states = ["sha256_3a_initial"]
    unroll = cert.lemma(
        "ShaUnroll",
        [("n", "Nat"), ("+bs", BYTES), ("+z", STATE)],
        equality(
            remaining(data("Succ", "n"), "bs", "z"),
            remaining("n", drop_block("bs"), compressed("z", "bs")),
            STATE,
        ),
        REFL,
    )
    trans = cert.transitivity("JoinHashState", STATE)
    for i in range(count):
        state = compress(state, padded[i * 64 : (i + 1) * 64], constants)
        lanes = [app("sha256_3a_octets", data("U32", word(value, 32))) for value in state]
        states.append(cert.define(f"ShaState{i+1}", STATE, data("sha256_3a_Working", *lanes)))
        cert.define(f"ShaStep{i}", equality(compressed(states[i], chunks[i]), states[i + 1], STATE), REFL)
    if bytes.fromhex("".join(f"{lane:08x}" for lane in state)) != hashlib.sha256(payload).digest():
        raise ValueError("SHA-256 compression witnesses disagree with hashlib")

    final = states[-1]
    cert.define(f"ShaSuffix{count}", equality(remaining(natural(0), chunks[-1], final), final, STATE), REFL)
    for i in reversed(range(count)):
        n = natural(count - i - 1)
        tail, after = drop_block(chunks[i]), compressed(states[i], chunks[i])
        before = remaining(data("Succ", n), chunks[i], states[i])
        expanded = remaining(n, tail, after)
        resumed = remaining(n, chunks[i + 1], states[i + 1])
        drop = cert.define(f"ShaDrop{i}", equality(tail, chunks[i + 1], BYTES), REFL)
        replace_state = rewrite(f"ShaStep{i}", REFL, equality(expanded, remaining(n, tail, "hole"), STATE))
        replace_tail = rewrite(
            drop, replace_state, equality(expanded, remaining(n, "hole", states[i + 1]), STATE)
        )
        unfolded = app(unroll, n, "+" + chunks[i], "+" + states[i])
        step = join(trans, before, expanded, resumed, unfolded, replace_tail)
        cert.define(
            f"ShaSuffix{i}",
            equality(before, final, STATE),
            join(trans, before, resumed, final, step, f"ShaSuffix{i+1}"),
        )
    return count, chunks[0], final


def framed(payload):
    return app("List.append", "-.Q2", OCTET, payload, app("sha256_3a_padding", "+" + payload))


def block_count(payload):
    return app("Nat.div", app("List.length", "-.Q2", OCTET, payload), natural(64))


def render(state):
    digest = app("sha256_3a_as__digest", app("abi_3a_Abi.word", app("sha256_3a_digest__bytes", state)))
    return app("runtime_3a_bytes", app("bytes32_3a_to__word", digest), data("Nil"))


def initial_hash(count, padded):
    return render(remaining(count, padded, "sha256_3a_initial"))


def prove_digest(cert, payload, buffers):
    count, padded, final = digest_blocks(cert, payload, buffers)
    input_term = buffers.bytes(payload)
    expected = buffers.bytes(hashlib.sha256(payload).digest())
    count_term, fixed = block_count(padded), natural(count)
    trans = cert.transitivity("JoinDigest", BYTES)
    cert.lemma(
        "ShaShape",
        [("+bs", BYTES)],
        equality(app(HASH, "bs"), initial_hash(block_count(framed("bs")), framed("bs")), BYTES),
        REFL,
    )
    cert.define("ShaPadding", equality(framed(input_term), padded, BYTES), REFL)
    cert.define("ShaCount", equality(count_term, fixed, "Nat"), REFL)
    actual = app(HASH, input_term)
    expanded = initial_hash(block_count(framed(input_term)), framed(input_term))
    measured = initial_hash(count_term, padded)
    start = initial_hash(fixed, padded)
    result = render(final)
    padding_proof = rewrite(
        "ShaPadding", REFL, equality(expanded, initial_hash(block_count("hole"), "hole"), BYTES)
    )
    count_proof = rewrite("ShaCount", REFL, equality(measured, initial_hash("hole", padded), BYTES))
    state_proof = rewrite("ShaSuffix0", REFL, equality(start, render("hole"), BYTES))
    to_measured = cert.define(
        "ShaFramed",
        equality(actual, measured, BYTES),
        join(trans, actual, expanded, measured, app("ShaShape", "+" + input_term), padding_proof),
    )
    to_state = cert.define(
        "ShaToState",
        equality(measured, result, BYTES),
        join(trans, measured, start, result, count_proof, state_proof),
    )
    octets = cert.define("ShaFinalBytes", equality(result, expected, BYTES), REFL)
    to_bytes = cert.define(
        "ShaBytes",
        equality(measured, expected, BYTES),
        join(trans, measured, result, expected, to_state, octets),
    )
    cert.define(
        "ShaVerified",
        equality(actual, expected, BYTES),
        join(trans, actual, measured, expected, to_measured, to_bytes),
    )
    return input_term, expected


def parameterize_method(cert, book):
    # Abstract the hash function from the three actual compiled bodies. The
    # OriginalDigest lemma below independently checks this specialization at the
    # original dispatcher. Hand-authoring a second entry would miss that check.
    definitions = {}
    for entry in book.decode().strip().split("\n\n"):
        name, declaration = entry.split(" : ", 1)
        definitions[name] = declaration.split(" =\n  ", 1)
    hash_type, _ = definitions[HASH]
    substitutions = {HASH: "chash"}
    for name, parameterized in [
        ("precompile__calls_3a_sha256", "ParameterizedSha"),
        ("action.digest", "ParameterizedAction"),
        ("method", "ParameterizedMethod"),
    ]:
        ty, body = definitions[name]
        lifted = re.sub(r"[A-Za-z_][A-Za-z0-9_.]*", lambda match: substitutions.get(match[0], match[0]), body)
        if lifted == body:
            raise ValueError(f"missing original SHA dependency in {name}")
        cert.lemma(parameterized, [("chash", hash_type)], ty, lifted)
        substitutions[name] = app(parameterized, "chash")
    return hash_type


def prove_receipt(index, payload, buffers, book, model, frame, observe, expected_receipt):
    cert = Certificate()
    message, digest = prove_digest(cert, payload, buffers)
    hash_type = parameterize_method(cert, book)
    state, balance, env, raw = frame
    run_type = app("trace_3a_Run", "-" + model)
    receipt_type = app("AnchorReceipt", "-" + model)
    decoded_type = app("Maybe", "-.Q2", "-Call")

    def selected(selection, context, initial, liquid, method="method"):
        decoder = "λunusedRaw => " + selection
        action = app("uniform_3a_entry", "-" + model, "-Call", decoder, method, data("Nil"))
        return app("uniform_3a_run", "-" + model, action, context, initial, liquid)

    def call(message):
        return data("Some", data("Call.digest", message))

    def typed(hash_function, message, context, initial, liquid):
        return selected(call(message), context, initial, liquid, app("ParameterizedMethod", hash_function))

    def replay(hash_function):
        return observe(typed(hash_function, message, env, state, balance))

    def with_answer(answer):
        return replay("λignored => " + answer)

    cert.lemma(
        "RawSelected",
        [("s", model), ("bal", "numbers_3a_U256"), ("env", "chain_3a_Env"), ("raw", BYTES)],
        equality(
            app("observed__entry", "s", "bal", "env", "raw"),
            selected(app("decode", "raw"), "env", "s", "bal"),
            run_type,
        ),
        REFL,
    )
    cert.lemma(
        "OriginalDigest",
        [("bs", BYTES), ("s", model), ("bal", "numbers_3a_U256"), ("env", "chain_3a_Env")],
        equality(selected(call("bs"), "env", "s", "bal"), typed(HASH, "bs", "env", "s", "bal"), run_type),
        REFL,
    )
    run_trans = cert.transitivity("JoinRun", run_type)
    receipt_trans = cert.transitivity("JoinReceipt", receipt_type)
    selection = call(message)
    undecoded = app("decode", raw)
    decode_proof = cert.define("VerifiedCalldata", equality(undecoded, selection, decoded_type), REFL)
    public = app("observed__entry", *frame)
    original = selected(undecoded, env, state, balance)
    decoded = selected(selection, env, state, balance)
    specialized = typed(HASH, message, env, state, balance)
    select_proof = rewrite(
        decode_proof, REFL, equality(original, selected("hole", env, state, balance), run_type)
    )
    project_proof = app("OriginalDigest", message, state, balance, env)
    run_proof = cert.define(
        "RawDigestRun",
        equality(public, specialized, run_type),
        join(
            run_trans,
            public,
            original,
            specialized,
            app("RawSelected", *frame),
            join(run_trans, original, decoded, specialized, select_proof, project_proof),
        ),
    )

    # The queried input and the digest proof have independent origins. This
    # equality checks that the actual typed method invokes its parameter on the
    # exact bytes received in the recorded precompile request.
    generic = cert.lemma(
        "CapturedInput",
        [("-chash", hash_type)],
        equality(replay("chash"), with_answer(app("chash", message)), receipt_type),
        REFL,
    )
    actual = observe(public)
    invoked = replay(HASH)
    computed = with_answer(app(HASH, message))
    answered = with_answer(digest)
    projection = rewrite(run_proof, REFL, equality(actual, observe("hole"), receipt_type))
    query = cert.define(
        "CapturedQuery",
        equality(actual, computed, receipt_type),
        join(receipt_trans, actual, invoked, computed, projection, app(generic, "-" + HASH)),
    )
    reply = rewrite("ShaVerified", REFL, equality(computed, with_answer("hole"), receipt_type))
    result = cert.define("CapturedResult", equality(answered, expected_receipt, receipt_type), REFL)
    cert.define(
        f"Anchor{index}",
        equality(actual, expected_receipt, receipt_type),
        join(
            receipt_trans,
            actual,
            computed,
            expected_receipt,
            query,
            join(receipt_trans, computed, answered, expected_receipt, reply, result),
        ),
    )
    return "".join(cert.declarations)
