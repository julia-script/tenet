"""Check closed uniform outcomes against independent Cancun receipts."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from uniform_packed_state import scalar_fields
from uniform_banked_layout import Layout
import uniform_map_values
import uniform_sha256


from uniform_words import applications, data, natural, word


class BytePool:
    """Keep large return buffers below the textual kernel parser's nesting bound."""
    def __init__(self):
        self.known = {b"": data("Nil")}
        self.definitions = {}
        self.octets = set()
        n = data("Zero")
        for _ in range(8):
            n = data("Succ", n)
        self.definitions["AnchorOctet"] = f"AnchorOctet : *(.Q2) = (Word {n})\n"

    def bytes(self, raw):
        if raw in self.known:
            return self.known[raw]
        tail = data("Nil")
        for end in range(len(raw), 0, -48):
            start = max(0, end - 48)
            value = raw[start:]
            if value in self.known:
                tail = self.known[value]
                continue
            for v in reversed(raw[start:end]):
                octet = f"AnchorOctet{v}"
                if octet not in self.octets:
                    self.octets.add(octet)
                    self.definitions[octet] = f"{octet} : AnchorOctet = {word(v,8)}\n"
                tail = data("Con", octet, tail)
            name = "AnchorBuffer" + hashlib.sha256(value).hexdigest()
            self.definitions[name] = f"{name} : trace_3a_Bytes = {tail}\n"
            self.known[value] = tail = name
        return tail

    def flush(self, out):
        out.writelines(self.definitions.values())
        self.definitions.clear()


def blob(corpus, ident):
    value = bytes.fromhex(corpus["blobs"][ident])
    if hashlib.sha256(value).hexdigest() != ident:
        raise ValueError(f"corrupted anchor blob {ident}")
    return value


def integer(obj, key):
    val = obj.get(key, 0)
    return int(val, 16) if isinstance(val, str) else val


def state(corpus, key, address):
    accounts = corpus["states"][key]
    packed = json.dumps(accounts, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(packed).hexdigest() != key:
        raise ValueError(f"corrupted anchor state {key}")
    return accounts.get(address, {})


def mapping_paths(corpus, mapping, base_slots=None, key_widths=None):
    if not mapping:
        return {}
    from eth_hash.auto import keccak
    def slot(key, base):
        return int.from_bytes(keccak(key.to_bytes(32, "big") + base.to_bytes(32, "big")), "big")
    candidates = set()
    call_words = set()
    for accounts in corpus["states"].values():
        candidates.update(int(address, 16) for address in accounts)
    for root in corpus["cases"]:
        pending = [root]
        while pending:
            case = pending.pop()
            pending.extend(case["children"])
            candidates.update(int(case[k], 16) for k in ("address", "sender") if case.get(k))
            raw = blob(corpus, case["data"])[4:]
            words = tuple(int.from_bytes(raw[j:j + 32], "big") for j in range(0, len(raw) - 31, 32))
            candidates.update(words)
            call_words.add(words)
            for _, topics, _ in case["logs"]:
                candidates.update(int(t, 16) for t in topics)
    observed = {}
    for digest, (key, base) in corpus.get("mappingPreimages", {}).items():
        key, base = int(key, 16), int(base, 16)
        if slot(key, base) != int(digest, 16):
            raise ValueError("invalid recorded Keccak mapping preimage")
        candidates.add(key)
        observed[int(digest, 16)] = key, base
    paths = {}
    for base, depth in mapping.items():
        widths = (key_widths or {}).get(base, [160] * depth)
        physical = base if base_slots is None else base_slots.get(base, base)
        if depth > 2:
            # A recorded preimage chain proves the complete mapping path.
            # Older recordings omit the preimages. Propose complete key tuples
            # from calldata; accept their exactly computed physical slot only.
            for digest in observed:
                inner = digest
                path = []
                while len(path) < depth and inner in observed:
                    key, inner = observed[inner]
                    path.append(key)
                if len(path) == depth and inner == physical:
                    keys = path[::-1]
                    if all(key.bit_length() <= bits for key, bits in zip(keys, widths)):
                        paths[digest] = (base, *keys)
            for words in call_words:
                for at in range(len(words) - depth + 1):
                    keys = words[at:at+depth]
                    for final in (keys[-1], (keys[-1] + 1) % 2**widths[-1]):
                        path = (*keys[:-1], final)
                        if all(key.bit_length() <= bits for key, bits in zip(path, widths)):
                            digest = physical
                            for key in path:
                                digest = slot(key, digest)
                            paths[digest] = (base, *path)
            continue
        # Old original fixtures preserve the slot hash without a Keccak
        # preimage. Include adjacent words for source keys such as index+1.
        # A proposed logical path is usable only if its exact digest matches.
        keys = candidates
        if 256 in widths:
            keys = candidates | {(k+1) % 2**256 for k in candidates}
        for k in sorted(k for k in keys if k.bit_length() <= widths[0]):
            outer = slot(k, base if base_slots is None else base_slots.get(base, base))
            if depth == 1:
                paths[outer] = (base, k)
            else:
                for inner in sorted(x for x in keys if x.bit_length() <= widths[1]):
                    paths[slot(inner, outer)] = (base, k, inner)
    return paths


def check_scalar_projection(specs, fields, mapping, base_slots, constants):
    if not specs:
        return
    expected = {str(i) for i in range(fields) if i not in mapping}
    if set(specs) != expected:
        raise ValueError("each scalar field needs an explicit reference source")
    occupied = list(base_slots.values()) + list(constants)
    masks = {}
    for spec in specs.values():
        if "type" in spec:
            if spec["type"] not in ("I256", "Bytes32") or spec["bits"] != 256:
                raise ValueError("invalid nominal scalar storage type")
            spec = {key: value for key, value in spec.items() if key != "type"}
        if not 1 <= spec["bits"] <= 256:
            raise ValueError("invalid scalar projection width")
        if set(spec) == {"transient", "bits"} and spec["transient"] >= 0:
            occupied.append(("transient", spec["transient"]))
        elif set(spec) == {"slot", "bits"} and spec["slot"] >= 0:
            occupied.append(spec["slot"])
        elif set(spec) == {"slot", "offset", "bits"}:
            slot, offset, bits = (spec[k] for k in ("slot", "offset", "bits"))
            if slot < 0 or offset < 0 or offset+bits > 256:
                raise ValueError("invalid packed scalar projection")
            mask = ((1 << bits)-1) << offset
            if masks.get(slot,0) & mask:
                raise ValueError("overlapping packed fields in the reference projection")
            masks[slot] = masks.get(slot,0) | mask
        elif set(spec) != {"immutableOffsets", "bits"} or not spec["immutableOffsets"]:
            raise ValueError("invalid scalar slot or immutable projection")
    if len(occupied) != len(set(occupied)) or set(occupied) & masks.keys():
        raise ValueError("overlapping physical fields in the reference projection")


def source_state(name, fields, account, mapping, paths, layout=None, constants=None, scalar_specs=None, code=b"", key_widths=None, leaf_types=None, positions=None):
    if layout is not None and not mapping and not scalar_specs:
        return data(name, *(word(value, bits) for value, bits in scalar_fields(layout, fields, account)))
    slots = {int(k, 16): int(v, 16) for k, v in account.get("storage", {}).items() if int(v, 16)}
    for slot, expected in (constants or {}).items():
        if (slot in slots or account.get("code")) and slots.pop(slot, 0) != expected:
            raise ValueError(f"reference metadata at slot {slot} differs from the source constant")
    transient = {int(k, 16): int(v, 16) for k, v in account.get("transient", {}).items() if int(v, 16)}
    values = []
    for i in range(fields):
        if i in mapping:
            values.append(data("None"))
            continue
        spec = (scalar_specs or {}).get(str(i), {"slot": i, "bits": 256})
        scalar_type = spec.get("type")
        if scalar_type:
            spec = {key: value for key, value in spec.items() if key != "type"}
        if set(spec) == {"transient", "bits"}:
            value = transient.pop(spec["transient"], 0)
        elif set(spec) == {"slot", "bits"}:
            value = slots.pop(spec["slot"], 0)
        elif set(spec) == {"slot", "offset", "bits"}:
            slot, offset, bits = (spec[k] for k in ("slot", "offset", "bits"))
            mask = (1 << bits)-1
            value = (slots.get(slot,0) >> offset) & mask
            remaining = slots.get(slot,0) & ~(mask << offset)
            if remaining:
                slots[slot] = remaining
            else:
                slots.pop(slot,None)
        elif set(spec) == {"immutableOffsets", "bits"}:
            offsets = spec["immutableOffsets"]
            if not offsets or any(at < 0 or (code and at + 32 > len(code)) for at in offsets):
                raise ValueError("invalid Solidity immutable reference")
            copies = {int.from_bytes(code[at:at + 32], "big") for at in offsets}
            if len(copies) != 1:
                raise ValueError("Solidity immutable copies disagree in deployed code")
            value = copies.pop()
        else:
            raise ValueError(f"unknown scalar projection for field {i}")
        encoded = word(value, spec["bits"])
        if scalar_type:
            encoded = data({"I256": "signed_3a_Signed", "Bytes32": "bytes32_3a_Bytes32"}[scalar_type], encoded)
        values.append(data("access_3a_TransientSlot", encoded) if "transient" in spec else encoded)
    if transient:
        raise ValueError("unaccounted reference transient storage")
    typed_entries = {field: {} for field in leaf_types or {}}
    for index, value in sorted(slots.items()):
        if positions and index in positions:
            path, offset, _ = positions[index]
            base, keys = path[0], tuple(path[1:])
            if isinstance(leaf_types[base], uniform_map_values.Record):
                typed_entries[base].setdefault(keys, {})[offset] = value
            else:
                typed_entries[base][keys] = value
            continue
        if index not in paths:
            raise ValueError(f"missing declared mapping preimage for storage slot {index:#x}")
        base, *keys = paths[index]
        if base in typed_entries:
            raise ValueError("storage word is outside the declared mapping value layout")
        widths = (key_widths or {}).get(base, [160] * len(keys))
        words = [word(k, n) for k, n in zip(keys, widths)]
        args = [values[base], *words, word(value, 256)]
        if len(keys) == 2:
            args[0] = "+" + args[0]
            args[1] = "+" + args[1]
        if all(n == 160 for n in widths):
            action = "map__words_3a_put" if len(keys) == 1 else "map__words_3a_nested__put"
        else:
            action = "map__words_3a_put__word" if len(keys) == 1 else "map__words_3a_put__pair"
            args = ["+" + natural(n) for n in widths] + args
        values[base] = applications(action, *args)
    for field, entries in typed_entries.items():
        values[field] = uniform_map_values.trie(entries.items(), key_widths[field], leaf_types[field], word, natural, data, applications)
    return data(name, *values)


def listed(values):
    tail = data("Nil")
    for value in reversed(values):
        tail = data("Con", value, tail)
    return tail


def save_blob(corpus, value):
    key = hashlib.sha256(value).hexdigest()
    corpus["blobs"][key] = value.hex()
    return key


def owned_logs(corpus, case, pool):
    logs = list(case["logs"])
    # The Cancun receipt includes successful descendants' logs. Their own
    # uniform frames are checked independently, so subtract each contiguous
    # child log sequence before comparing this action's emissions.
    for child in case["children"]:
        emitted = child["logs"] if child["status"] == "success" else []
        if emitted and case["status"] == "success":
            at = next((i for i in range(len(logs)) if logs[i:i+len(emitted)] == emitted), None)
            if at is None:
                raise ValueError("child logs absent from committed parent receipt")
            del logs[at:at+len(emitted)]
    result = []
    for emitter, topics, payload in logs:
        if emitter != case["address"]:
            raise ValueError("unaccounted foreign log emitter")
        result.append(data("trace_3a_Log", listed([word(int(k,16),256) for k in topics]), pool.bytes(blob(corpus,payload))))
    return result


def proposition(corpus, idx, case, state_name, field_count, mapping, paths, pool,
                stipend=False, constants=None, *, invalid_empty_failure=False, source_book=None, flip_termination=False):
    # Some legacy Solidity arithmetic executes INVALID. This opt-in compares
    # only the empty public failure, rollback and observable handoffs. The
    # original outcome and zero remaining gas stay explicit in its fixture.
    invalid = case["status"] == "InvalidInstruction" and invalid_empty_failure
    if invalid and (case.get("remainingGas") != 0 or blob(corpus,case["output"])):
        raise ValueError("malformed exceptional arithmetic halt")
    if not invalid and case["status"] not in ("success", "Revert", "WriteProtection"):
        raise ValueError("unsupported frame termination")
    if case["status"] == "WriteProtection" and (not case["static"] or blob(corpus, case["output"])):
        raise ValueError("malformed static write-protection receipt")
    create = case["kind"] == "create"
    address = case["address"]
    env = case["environment"]
    before = state(corpus, case["before"], address)
    after = state(corpus, case["after"], address)
    entered = state(corpus, case["at_entry"], address)
    funded = integer(entered, "balance")
    reverted = case["status"] != "success"
    leaves = corpus.get("leafTypes", {})
    positions = corpus.get("mapPositions")
    if positions and uniform_map_values.padding(before, positions) != uniform_map_values.padding(after, positions):
        raise ValueError("changed unused bits in a typed mapping slot")
    physical = corpus.get("bankedLayout")
    if physical and physical.padding(before) != physical.padding(after):
        raise ValueError("frame changed padding or unrelated physical storage")
    def typed(account):
        if physical:
            return physical.state(state_name, account, data, word)
        code = blob(corpus, account["code"]) if corpus.get("projectedScalars") and account.get("code") else b""
        return source_state(state_name, field_count, account, mapping, paths, corpus.get("storageLayout"),
                            constants, corpus.get("projectedScalars"), code, corpus.get("keyWidths"), leaves, positions)

    initial = "empty__state" if create else typed(entered)
    expected_state = typed(after)
    if reverted and (after.get("storage", {}) != before.get("storage", {}) or
                     after.get("transient", {}) != before.get("transient", {})):
        raise ValueError("reverted frozen frame leaked a write")
    payload = blob(corpus, case["constructor_args"] if create else case["data"])
    output = blob(corpus, case["output"])
    if create and not reverted:
        if output != blob(corpus, corpus["runtime"]) or after["code"] != corpus["runtime"]:
            raise ValueError("successful frozen creation returned unexpected runtime")
        output = b""
    environment = data("chain_3a_Env", word(int(case["sender"],16),160), word(integer(case,"value"),256),
                       word(integer(env,"timestamp"),256), word(integer(env,"block"),256),
                       word(int(address,16),160), word(integer(env,"chain"),256), data("True" if case["static"] else "False"))
    frame = (initial, word(funded,256), environment, pool.bytes(payload))
    execution = applications("observed__init" if create else "observed__entry", *frame)
    # U.write maps write protection to an empty failure. The independent JSON
    # preserves its exceptional-halt status, which includes a gas consequence.
    done = data("AnchorReverted", pool.bytes(output)) if reverted != flip_termination else data("AnchorComplete",expected_state,pool.bytes(output))
    answers, requests = [], []
    liquid = funded
    for child in case["children"]:
        held = state(corpus, child["before"],address)
        back = state(corpus, child["after"],address)
        if integer(held,"balance") != liquid:
            raise ValueError("unexplained balance change before handoff")
        target = word(int(child["address"],16),160)
        arg = pool.bytes(blob(corpus,child["data"]))
        if child["kind"] == "staticcall":
            requests.append(data("AnchorAsked",typed(held),data("trace_3a_Query",target,arg)))
        elif child["kind"] == "call":
            if stipend and integer(child,"gas") != 2300:
                raise ValueError("recipient did not receive the fixed 2300 gas budget")
            policy = "trace_3a_Stipend" if stipend else "trace_3a_Request"
            requests.append(data("AnchorPaid",typed(held),data(policy,target,word(integer(child,"value"),256),arg)))
        else:
            raise ValueError(f"unsupported outward action {child['kind']}")
        reply = data("trace_3a_Good" if child["status"] == "success" else "trace_3a_Bad",pool.bytes(blob(corpus,child["output"])))
        liquid = integer(back,"balance")
        answers.append((typed(back),word(liquid,256),reply))
    if integer(after,"balance") != (integer(before,"balance") if reverted else liquid):
        raise ValueError("unexplained terminal balance")
    replies = data("AnchorEmpty")
    # Each observation is positioned between two immediate child frames.
    # The checked observer binds the full address and consumes the bit without
    # adding a child or changing its account. Several reads may share a position.
    observations = case.get("codeObservations", [])
    if any(not 0 <= row["afterChildren"] <= len(answers) or type(row["present"]) is not bool for row in observations):
        raise ValueError("invalid code observation in the frame")
    if [row["afterChildren"] for row in observations] != sorted(row["afterChildren"] for row in observations):
        raise ValueError("unordered code observations")
    for position in reversed(range(len(answers) + 1)):
        for row in reversed([item for item in observations if item["afterChildren"] == position]):
            target = word(int(row["address"], 16), 160)
            replies = data("AnchorCode", target, data("True" if row["present"] else "False"), replies)
        if position:
            replies = data("AnchorAnswer", *answers[position - 1], replies)
    logs = owned_logs(corpus,case,pool)
    fuel = data("Zero")
    for _ in range(4 + len(requests) + len(logs) + len(observations)):
        fuel = data("Succ",fuel)
    def observe(run):
        return applications("anchor__observe","-"+state_name,fuel,run,replies)

    left = observe(execution)
    right = data("AnchorReceipt",done,listed(requests),listed(logs))
    if source_book is not None and corpus["project"] == "precompiles" and len(case["children"]) == 1:
        child = case["children"][0]
        if child["kind"] == "staticcall" and int(child["address"],16) == 2:
            message = blob(corpus,child["data"])
            if len(message) >= 1024:
                return uniform_sha256.prove_receipt(idx,message,pool,source_book,state_name,frame,observe,right)
    return f"Anchor{idx} : {{{left} == {right} : (AnchorReceipt -{state_name})}} = {{==}}\n"


def subject_frames(corpus):
    """A factory or Solidity comparison harness can enclose a subject frame."""
    targets = []
    foreign = 0
    creation = blob(corpus, corpus["creation"])
    for root in corpus["cases"]:
        pending = [root]
        while pending:
            case = pending.pop()
            pending.extend(reversed(case["children"]))
            code = blob(corpus, case["code"])
            if case["kind"] == "create":
                matches = ("constructor_args" in case and
                           code == creation + blob(corpus, case["constructor_args"]))
            else:
                matches = case["code"] == corpus["runtime"]
            if matches:
                targets.append(dict(case, environment=root["environment"]))
            else:
                foreign += 1
    if not targets:
        raise ValueError("no frames executed the fixture's recorded creation or runtime image")
    return targets, foreign


def reject_spare_bit(corpus, cases, config, mapping, paths, bank, slot, mask, diagnostic):
    unused = ((1 << 256) - 1) ^ mask
    bit = unused & -unused
    altered = next(c.copy() for c in cases if c["kind"] != "create" and c["status"] == "success")
    address = altered["address"]
    accounts = corpus["states"][altered["after"]].copy()
    account = accounts[address].copy()
    cells = account.get(bank, {}).copy()
    pointer = hex(slot)
    cells[pointer] = hex(int(cells.get(pointer, "0x0"), 16) ^ bit)
    account[bank] = cells
    accounts[address] = account
    encoded = json.dumps(accounts, sort_keys=True, separators=(",", ":")).encode()
    altered["after"] = hashlib.sha256(encoded).hexdigest()
    changed = dict(corpus, states={**corpus["states"], altered["after"]: accounts})
    try:
        proposition(changed, len(cases), altered, config.state, config.fields, mapping, paths, BytePool())
    except ValueError as error:
        if str(error) != diagnostic:
            raise
    else:
        raise ValueError(f"spare-bit change in {bank} passed the receipt check")


def check_spare_bits(corpus, cases, config, mapping, paths):
    # Flip a physically unowned bit without changing any source observation.
    if "bankedLayout" in corpus:
        layout = corpus["bankedLayout"]
        for bank in {bank for bank, _ in layout.fields}:
            partial = next(((slot, mask) for (transient, slot), mask in layout.used.items()
                            if transient == bank and mask.bit_count() < 256), None)
            if partial:
                reject_spare_bit(corpus, cases, config, {}, {}, "transient" if bank else "storage",
                                 *partial, "frame changed padding or unrelated physical storage")
    for field, kind in corpus.get("leafTypes", {}).items():
        base = next(k for k, path in paths.items() if path[0] == field)
        for offset, mask in uniform_map_values.masks(kind).items():
            if mask.bit_count() < 256:
                slot = (base + offset) % 2**256
                reject_spare_bit(corpus, cases, config, mapping, paths, "storage", slot, mask,
                                 "changed unused bits in a typed mapping slot")


def export_observer(tenet, original_file, source, book, *, original=None, env=None):
    if original is None:
        original = original_file.read_text()
    observer = Path(__file__).resolve().parent / "fixtures/uniform-receipt.tenet"
    local = re.compile(r"(?m)^(import\s+)(\.{1,2}/[^\s]+)")
    original = local.sub(lambda m: m[1] + str((original_file.parent / m[2]).resolve()), original)
    observation = observer.read_text().replace("F.", "AnchorFrame.").replace("N.", "AnchorNumbers.")
    source.write_text("import Tenet.Frame as AnchorFrame\nimport Tenet.Numbers as AnchorNumbers\n" +
                      original + "\n" + observation)
    subprocess.run([tenet, "prove", "--verdict", source, "-o", book], env=env, check=True)


def kernel_environment(tenet, scratch):
    if not os.environ.get("TENET_FRAME_REPORTS"):
        return None
    verifier = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
    home = scratch / "home"
    home.mkdir()
    return {"HOME": str(home), "PATH": "", "TENET_BENDTT": verifier}


def reject_wrong_compression(tenet, book):
    """Both kernels must reject one changed bit of the untrusted intermediate state."""
    declarations = []
    changed = False
    for line in book.read_text().splitlines(keepends=True):
        if line.startswith("ShaState1 : "):
            line, count = re.subn(r"\.((?:True|False)),", lambda m: ".False," if m[1] == "True" else ".True,",
                                   line, count=1)
            changed = count == 1
        declarations.append(line)
        if line.startswith("ShaStep0 : "):
            break
    else:
        raise ValueError("missing first SHA compression obligation")
    if not changed:
        raise ValueError("missing SHA chaining-state witness")
    mutant = book.with_name("wrong-sha-state.bendtt")
    mutant.write_text("".join(declarations))
    official = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
    for command, diagnostic in (([tenet, "kernel", "--native", mutant], "native type check rejected ShaStep0"),
                                ([official, mutant], "In ShaStep0:")):
        result = subprocess.run(command, text=True, capture_output=True)
        if not result.returncode or diagnostic not in result.stdout + result.stderr:
            raise ValueError(f"changed SHA state did not fail at its compression step: {result.stderr}")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tenet", type=Path, required=True)
    args.add_argument("--corpus", type=Path, required=True)
    args.add_argument("--replay-tools", type=Path, help="recover exact CALL/STATICCALL opcodes by replaying the original Cancun code")
    args.add_argument("--source", type=Path, required=True)
    args.add_argument("--check-negative", action="store_true",
                      help="check that a changed successful byte result fails its proposition")
    args.add_argument("--check-terminations", action="store_true",
                      help="refute a swapped source success/failure for each frozen Cancun termination")
    args.add_argument("--batch-size", type=int,
                      help="check at most this many independent receipt equations per kernel book")
    args.add_argument("--state", required=True)
    args.add_argument("--fields", type=int, required=True)
    args.add_argument("--stipend", action="store_true",
                      help="require every CALL to deliver exactly 2300 gas and expose the fixed policy in its checked request")
    args.add_argument("--mapping", action="append", default=[], metavar="FIELD:DEPTH[:PHYSICAL_SLOT]",
                      help="logical field number and nesting depth; an optional physical mapping slot locates reference state")
    args.add_argument("--solidity-layout", type=Path,
                      help="frozen generated corpus containing the reference solc layout, including struct members")
    args.add_argument("--transient-member", action="append", default=[], metavar="INDEX:SLOT:OFFSET:TYPE",
                      help="insert a transient field into the source tuple using its independently known Solidity layout")
    args.add_argument("--mapping-layout", type=Path, help="authenticated Solidity layout for typed map leaves")
    args.add_argument("--keys", action="append", default=[], metavar="FIELD:WIDTH[:WIDTH]",
                      help="trie key widths, in Solidity storage hashing order")
    args.add_argument("--scalar", action="append", default=[], metavar="FIELD:BANK:SLOT:BITS[:TYPE]",
                      help="physical reference layout for scalar fields in persistent or transient storage")
    args.add_argument("--constant-slot", action="append", default=[], metavar="SLOT:VALUE",
                      help="verify a stored reference constant represented by a source view")
    config = args.parse_args()
    if config.batch_size is not None and config.batch_size < 1:
        args.error("--batch-size must be positive")
    tenet = config.tenet.resolve()
    content = gzip.decompress(config.corpus.read_bytes())
    corpus_digest = hashlib.sha256(content).hexdigest()
    corpus = json.loads(content)
    del content
    if corpus["format"] != 1 or not corpus["cases"]:
        raise ValueError("expected nonempty v1 frozen Cancun corpus")
    original = config.source.read_bytes()
    source_digest = hashlib.sha256(original).hexdigest()
    expected_source = corpus.get("tenet_source_sha256")
    if expected_source and source_digest != expected_source:
        raise ValueError("candidate Tenet source differs from the frozen Solidity control")
    if config.replay_tools:
        from uniform_call_opcodes import recover
        recover(config.corpus, corpus, config.replay_tools)
    cases, foreign = subject_frames(corpus)
    mapping, base_slots = {}, {}
    for spec in config.mapping:
        values = tuple(int(x, 0) for x in spec.split(":"))
        if len(values) not in (2, 3) or values[0] in mapping:
            raise ValueError(f"invalid or repeated mapping {spec}")
        field, depth = values[:2]
        mapping[field] = depth
        base_slots[field] = values[2] if len(values) == 3 else field
    constants = {int(slot, 0): int(value, 0) for slot, value in
                 (spec.split(":") for spec in config.constant_slot)}
    if any(k < 0 or k >= config.fields or depth < 1 for k,depth in mapping.items()):
        raise ValueError("invalid mapping schema")
    if config.scalar:
        if "projectedScalars" in corpus:
            raise ValueError("explicit field layout conflicts with the recorded scalar projection")
        specs = {}
        for specification in config.scalar:
            field, bank, slot, bits, *nominal = specification.split(":")
            if len(nominal) > 1:
                raise ValueError("unexpected fields in scalar layout")
            if field in specs or bank not in ("slot", "transient"):
                raise ValueError("duplicate field or unsupported storage bank")
            specs[field] = {bank: int(slot, 0), "bits": int(bits)}
            if nominal:
                specs[field]["type"] = nominal[0]
        corpus["projectedScalars"] = specs
    check_scalar_projection(corpus.get("projectedScalars"), config.fields, mapping, base_slots, constants)
    widths = {}
    for spec in config.keys:
        field, *parts = [int(item) for item in spec.split(":")]
        if field in widths or len(parts) != mapping.get(field) or any(n not in (1, 160, 256) for n in parts):
            raise ValueError("incorrect trie key widths for the specified mapping")
        widths[field] = parts
    corpus["keyWidths"] = widths
    if config.mapping_layout:
        schema = json.loads(gzip.decompress(config.mapping_layout.read_bytes()))["storageLayout"]
        corpus["leafTypes"] = uniform_map_values.checked_leaves(schema, mapping, base_slots, widths)
    if config.solidity_layout:
        if mapping or constants or config.scalar:
            raise ValueError("mixed physical projections must be described by one schema")
        layout = json.loads(gzip.decompress(config.solidity_layout.read_bytes()))["storageLayout"]
        transient = [(int(i), int(slot), int(offset), ty) for i, slot, offset, ty in
                     (spec.split(":") for spec in config.transient_member)]
        physical = Layout(layout, transient)
        if len(physical.fields) != config.fields:
            raise ValueError("source field count disagrees with the Solidity layout")
        corpus["bankedLayout"] = physical
    paths = mapping_paths(corpus, mapping, base_slots, widths)
    if config.mapping_layout:
        corpus["mapPositions"] = uniform_map_values.locations(paths, corpus["leafTypes"])
    if config.check_negative:
        check_spare_bits(corpus, cases, config, mapping, paths)
    with tempfile.TemporaryDirectory(prefix="tenet-uniform-anchors-") as d:
        book = Path(d) / "anchors.bendtt"
        source = Path(d) / "anchored.tenet"
        env = kernel_environment(tenet, Path(d))
        export_observer(tenet, config.source, source, book, original=original.decode(), env=env)
        source_book = book.read_bytes()
        # Large SHA witnesses introduce named compression lemmas in their own book.
        # Keep the ordinary frames batched and each large certificate independent.
        limit = config.batch_size or len(cases)
        def needs_certificate(case):
            if corpus["project"] != "precompiles" or len(case["children"]) != 1:
                return False
            child = case["children"][0]
            return (child["kind"] == "staticcall" and int(child["address"], 16) == 2
                    and len(blob(corpus, child["data"])) >= 1024)
        def intervals():
            start = 0
            for i, case in enumerate(cases):
                if needs_certificate(case):
                    if start < i:
                        yield start, i
                    yield i, i + 1
                    start = i + 1
                elif i + 1 - start == limit:
                    yield start, i + 1
                    start = i + 1
            if start < len(cases):
                yield start, len(cases)
        batches = []
        report_dir = os.environ.get("TENET_FRAME_REPORTS")
        checked_wrong_state = False
        for start, end in intervals():
            book.write_bytes(source_book)
            pool = BytePool()
            with book.open("a") as out:
                for i in range(start, end):
                    goal = proposition(corpus,i,cases[i],config.state,config.fields,mapping,paths,pool,config.stipend,constants,source_book=source_book)
                    pool.flush(out)
                    out.write(goal)
            subprocess.run([tenet, "kernel", book], env=env, check=True)
            if config.check_negative and not checked_wrong_state and needs_certificate(cases[start]):
                reject_wrong_compression(tenet, book)
                checked_wrong_state = True
            if report_dir:
                batches.append({"start": start, "count": end - start,
                                "book_sha256": hashlib.sha256(book.read_bytes()).hexdigest()})

        def reject_receipt(case, label, flip_termination=False):
            book.write_bytes(source_book)
            pool = BytePool()
            with book.open("a") as out:
                goal = proposition(corpus,len(cases),case,config.state,config.fields,mapping,paths,pool,config.stipend,constants,flip_termination=flip_termination)
                pool.flush(out)
                out.write(goal)
            rejected = subprocess.run([tenet, "kernel", book], env=env, capture_output=True, text=True)
            if not rejected.returncode or f"native type check rejected Anchor{len(cases)}" not in rejected.stderr:
                raise ValueError(f"{label} did not fail the expected theorem: {rejected.stderr}")

        if config.check_terminations:
            official = subprocess.check_output([tenet, "verifier", "--install"], text=True).strip()
            for status in ("success", "Revert", "WriteProtection"):
                case = next((frame for frame in cases if frame["status"] == status), None)
                if case is None:
                    raise ValueError(f"missing frozen termination control for {status}")
                reject_receipt(case, f"changed {status} termination", flip_termination=True)
                independent = subprocess.run([official, book], capture_output=True, text=True)
                diagnostic = (independent.stdout + independent.stderr).splitlines()
                if not independent.returncode or f"In Anchor{len(cases)}:" not in diagnostic:
                    raise ValueError(f"released verifier did not reject the changed {status} receipt: {diagnostic}")

        if config.check_negative and corpus["project"] == "precompiles":
            # Change the child and caller results together. Simply forwarding a
            # successful STATICCALL result would accept this inconsistent digest.
            for address in (2, 3, 4):
                case = next(c for c in cases if c["status"] == "success" and len(c["children"]) == 1
                            and int(c["children"][0]["address"],16) == address and blob(corpus,c["children"][0]["output"]))
                child = case["children"][0]
                actual = blob(corpus,child["output"])
                incorrect = bytes([actual[0] ^ 1]) + actual[1:]
                output = blob(corpus,case["output"])
                offset = 64 if address == 4 else 0
                if output[offset:offset+len(actual)] != actual:
                    raise ValueError("precompile result absent at its declared ABI position")
                reply = dict(child,output=save_blob(corpus, incorrect))
                changed = dict(case, children=[reply], output=save_blob(corpus, output[:offset]+incorrect+output[offset+len(actual):]))
                reject_receipt(changed, f"altered caller and precompile {address} result")
                other = dict(child,address=f"{address+1:040x}")
                reject_receipt(dict(case,children=[other]), f"altered precompile {address} target")

        if config.check_negative and config.stipend:
            case = next(c for c in cases if any(k["kind"] == "call" for k in c["children"]))
            wrong = Path(d) / "wrong-policy.bendtt"
            wrong.write_bytes(source_book)
            pool = BytePool()
            with wrong.open("a") as out:
                goal = proposition(corpus,len(cases),case,config.state,config.fields,mapping,paths,pool,False,constants)
                pool.flush(out)
                out.write(goal)
            rejected = subprocess.run([tenet, "kernel", wrong], env=env, capture_output=True, text=True)
            if not rejected.returncode or f"native type check rejected Anchor{len(cases)}" not in rejected.stderr:
                raise ValueError("an available-gas request passed the fixed-stipend expectation")
        if config.check_negative:
            changed = next(c.copy() for c in cases if c["kind"] != "create" and c["status"] == "success")
            raw = bytearray(blob(corpus, changed["output"]))
            if raw:
                raw[-1] ^= 1
            else:
                raw.append(1)
            changed["output"] = save_blob(corpus, raw)
            reject_receipt(changed, "changed oracle result")
    if report_dir:
        report = {"project": corpus["project"], "corpus_sha256": corpus_digest,
                  "source_sha256": source_digest,
                  "roots": len(corpus["cases"]), "subject": dict(Counter(frame["status"] for frame in cases)),
                  "foreign": foreign, "negative_output": config.check_negative,
                  "termination_controls": config.check_terminations, "batches": batches}
        directory = Path(report_dir)
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
            json.dump(report, f, sort_keys=True)
        Path(f.name).replace(directory / (corpus_digest + ".json"))
    print(f"Both kernels checked {len(cases)} frozen {corpus['project']} frame outcomes; "
          f"{foreign} frames executed other images")


if __name__ == "__main__":
    main()
