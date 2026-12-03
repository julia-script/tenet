#!/usr/bin/env python3
"""Authenticate both frozen receipt cohorts and check the projects outside the feature suites."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
EXAMPLES = TOOLS.parent / "examples"
INDEXES = {
    "": "c646c071be6ce8c2b0d564075a278518981ea509738c70740b39d7f5e388853d",
    "generated": "b3737ba8c8ca9810d9524afa426778e53a7e428d4ebfcb65ad5ec21f940be388",
}
# SHA-256 of the sorted pathname and content digest pairs for the 48 original
# contract sources and their four imported project modules at 3fbac649.
SOURCE_DIGEST = "ed9d9156ab66d1a7fb0f49d946b8eb10f9ec26bc3e00744bcff6147efde97fa9"
PROJECTS = {
    "allowances", "batch-payments", "bool", "checked-send", "constructor", "continuation",
    "deposits", "event-history", "flash-loan", "frame-context", "guarded-init",
    "indicator", "register", "typed-constructor", "vault", "word-views",
}
MAPS = {"allowances": (1, 2), "deposits": (0, 1), "vault": (1, 1)}
CONTRACT = re.compile(r"(?m)^contract (\w+):")
IMPORT = re.compile(r"(?m)^import\s+(\./[^\s]+)\s+as\s+")


def feature_suites():
    load = lambda file: runpy.run_path(str(TOOLS / file))
    storage = load("check-storage-bank-entries.py")
    return [
        PROJECTS, {"bytes"}, set(load("check-contract-helpers.py")["PROJECTS"]),
        set(load("check-call-entries.py")["PROJECTS"]),
        {row[0] for row in load("check-scalar-feature-entries.py")["PROJECTS"]},
        {row[0] for row in storage["SCHEMAS"] + storage["SOLIDITY_LAYOUTS"]},
    ]


def source_closure(projects):
    contracts = {}
    pending = []
    for project in sorted(projects):
        matches = [(path, match[1]) for path in (EXAMPLES / project).glob("*.tenet")
                   if (match := CONTRACT.search(path.read_text()))]
        if len(matches) != 1:
            raise ValueError(f"expected one contract in {project}, found {matches}")
        contracts[project] = matches[0]
        pending.append(matches[0][0])
    content = {}
    while pending:
        path = pending.pop()
        relative = path.relative_to(EXAMPLES).as_posix()
        if relative not in content:
            src = path.read_bytes()
            content[relative] = hashlib.sha256(src).hexdigest()
            pending.extend((path.parent / name).resolve() for name in IMPORT.findall(src.decode()))
    digest = hashlib.sha256()
    for name, sha in sorted(content.items()):
        digest.update(f"{name}\0{sha}\n".encode())
    return contracts, digest.hexdigest()


def check_report(directory, expected, frames):
    path = directory / (expected["corpus_sha256"] + ".json")
    report = json.loads(path.read_bytes())
    if any(report.get(name) != value for name, value in expected.items()):
        raise ValueError(f"incorrect completed receipt report: {path}")
    if expected["project"] == "bool" and not report.get("termination_controls"):
        raise ValueError(f"missing the three checked termination controls in {path}")
    start = 0
    checked = set()
    for batch in report["batches"]:
        if (batch["start"] != start or batch["count"] <= 0 or
                batch["book_sha256"] in checked or not re.fullmatch(r"[0-9a-f]{64}", batch["book_sha256"])):
            raise ValueError(f"missing or invalid checked batch in {path}")
        start += batch["count"]
        checked.add(batch["book_sha256"])
    if start != frames:
        raise ValueError(f"{path}: only {start} of {frames} subject frames were checked")


def inventory(anchors, reports=None):
    suites = feature_suites()
    owners = Counter(name for suite in suites for name in suite)
    if len(owners) != 48 or set(owners.values()) != {1}:
        raise ValueError(f"expected one receipt suite for each of the 48 projects: {owners}")
    sources, source_hash = source_closure(owners)
    if source_hash != SOURCE_DIGEST:
        raise ValueError(f"original source closure changed: {source_hash}")
    observer = runpy.run_path(str(TOOLS / "check-uniform-anchors.py"))
    expected_reports = set()
    for cohort, expected in INDEXES.items():
        folder = anchors / cohort
        raw = (folder / "index.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"{folder} does not contain the frozen index")
        index = json.loads(raw)
        if set(index) != set(owners) or {p.name for p in folder.glob("*.json.gz")} != {n+".json.gz" for n in index}:
            raise ValueError(f"receipt inventory differs from the frozen projects in {folder}")
        roots = 0
        subject, foreign = Counter(), Counter()
        for project, meta in index.items():
            raw = gzip.decompress((folder / (project + ".json.gz")).read_bytes())
            if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
                raise ValueError(f"frozen corpus changed: {folder}/{project}")
            corpus = json.loads(raw)
            if corpus["project"] != project or len(corpus["cases"]) != meta["root_cases"]:
                raise ValueError(f"wrong project or root count in {folder}/{project}")
            roots += len(corpus["cases"])
            frames, others = observer["subject_frames"](corpus)
            statuses = Counter(frame["status"] for frame in frames)
            all_statuses = Counter()
            pending = list(corpus["cases"])
            while pending:
                frame = pending.pop()
                all_statuses[frame["status"]] += 1
                pending.extend(frame["children"])
            if (sum(all_statuses.values()) != len(frames) + others or
                    all_statuses.keys() - {"success", "Revert", "WriteProtection"}):
                raise ValueError(f"unaccounted frames or terminal statuses in {folder}/{project}: {all_statuses}")
            if "all_frames" in meta and meta["all_frames"] != sum(all_statuses.values()):
                raise ValueError(f"incorrect frame count in {folder}/{project}")
            if reports is not None:
                expected_reports.add(meta["sha256"] + ".json")
                source, _ = sources[project]
                check_report(reports, {"project": project, "corpus_sha256": meta["sha256"],
                             "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "negative_output": True,
                             "roots": len(corpus["cases"]), "subject": dict(statuses), "foreign": others}, len(frames))
            subject.update(statuses)
            foreign.update(all_statuses - statuses)
        print(f"{cohort or 'original'}: {len(index)} projects, {roots} roots, "
              f"{dict(sorted(subject.items()))} subject and {dict(sorted(foreign.items()))} foreign frames", flush=True)
    if reports is not None and {p.name for p in reports.iterdir()} != expected_reports:
        raise ValueError("completion directory differs from the 96 authenticated receipt cohorts")
    return sources


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tenet", type=Path, required=True)
    ap.add_argument("--anchors", type=Path, required=True)
    ap.add_argument("--project", choices=sorted(PROJECTS), action="append")
    ap.add_argument("--verify-reports", type=Path, help="verify the completed checks for all 96 cohorts")
    args = ap.parse_args()
    anchors = args.anchors.resolve()
    sources = inventory(anchors, args.verify_reports)
    if args.verify_reports is not None:
        print("Verified both-kernel receipt batches and negative controls for all 96 cohorts.")
        return
    env = os.environ.copy()
    env.pop("TENET_BEND", None)
    for project in args.project or sorted(PROJECTS):
        source, state = sources[project]
        file = project + ".json.gz"
        schema = anchors / "generated" / file
        layout = json.loads(gzip.decompress(schema.read_bytes()))["storageLayout"]["storage"]
        fields = len(layout)
        options = ["--solidity-layout", schema]
        if project in MAPS:
            index, depth = MAPS[project]
            options = ["--mapping", f"{index}:{depth}"]
        elif project == "flash-loan":
            fields = 1
            options = ["--scalar", "0:transient:0:256"]
        for cohort in INDEXES:
            cmd = [sys.executable, TOOLS / "check-uniform-anchors.py", "--tenet", args.tenet.resolve(),
                   "--source", source, "--state", state, "--fields", str(fields), "--corpus", anchors / cohort / file,
                   "--replay-tools", anchors.parent.parent, "--check-negative", *options]
            if project == "bool":
                cmd.append("--check-terminations")
            subprocess.run(cmd, env=env, check=True)


if __name__ == "__main__":
    main()
