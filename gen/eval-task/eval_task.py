"""The `eval` verb: build sample cases several times and score every run."""
from __future__ import annotations

import contextlib
import datetime
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import statistics
import sys
import traceback

import duckdb

SCORED_KINDS = ("value_conflict", "superseded", "contradiction", "cross_source", "dropped")

_USAGE = (
    "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N]"
    " [--case ID] [--cache DIR]\n"
)
_OPTIONS = ("--cases", "--out", "--runs", "--case", "--cache")


# ---------------------------------------------------------------- loading

def _tool_root() -> str:
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dep(slug: str, repo_root: str):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) and os.path.realpath(
        existing.__file__
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


# ---------------------------------------------------------------- cases file

def _strs(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def load_cases(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise ValueError(f"cannot read {path}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError(f"{path}: no cases list")
    base = os.path.dirname(os.path.abspath(path))

    def absolute(p):
        return os.path.normpath(os.path.join(base, p))

    seen = set()
    cases = []
    for case in data["cases"]:
        if not isinstance(case, dict):
            raise ValueError(f"{path}: a case is not an object")
        cid = case.get("id")
        dkey = case.get("disagreement_key")
        if (
            not isinstance(cid, str)
            or not re.fullmatch(r"[a-z0-9-]+", cid)
            or cid in seen
            or not _strs(case.get("sources"))
            or not case["sources"]
            or not _strs(case.get("extraction_keys"))
            or not (dkey is None or isinstance(dkey, str))
        ):
            raise ValueError(f"{path}: invalid case")
        seen.add(cid)
        out = dict(case)
        out["sources"] = [absolute(p) for p in case["sources"]]
        out["extraction_keys"] = [absolute(p) for p in case["extraction_keys"]]
        out["disagreement_key"] = None if dkey is None else absolute(dkey)
        cases.append(out)
    result = dict(data)
    result["cases"] = cases
    result["not_scored"] = data.get("not_scored", [])
    return result


# ---------------------------------------------------------------- database

def _read(con, table: str, columns: list[str]) -> list[tuple]:
    present = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_catalog = current_database()"
        " AND table_schema = 'main' AND table_name = ?",
        [table],
    ).fetchone()[0]
    if not present:
        return []
    cols = ", ".join(f'"{c}"' for c in columns)
    return con.execute(f'SELECT {cols} FROM main."{table}"').fetchall()


def _groups_match(groups, text: str) -> bool:
    low = text.lower()
    return all(any(alt.lower() in low for alt in group) for group in groups)


def _types_fit(types, entity_type) -> bool:
    return types == ["*"] or entity_type in types


# ---------------------------------------------------------------- extraction

def score_extraction(db_path: str, keys: list[dict], source_ids: list[str]) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    try:
        entity_rows = _read(con, "entity", ["entity_key", "entity_type", "name", "participant_id"])
        fact_rows = _read(
            con, "fact", ["entity_type", "entity_name", "kind", "attribute", "value", "source_id"]
        )
        link_rows = _read(con, "entity_link", ["from_entity_key", "relation", "to_entity_key"])
    finally:
        con.close()

    facts_by_entity: dict = {}
    for ftype, fname, kind, attribute, value, source_id in fact_rows:
        facts_by_entity.setdefault((ftype, fname.casefold()), []).append(
            (kind, attribute, value, source_id)
        )

    entities = []
    for key, etype, name, participant in entity_rows:
        text = name
        sources = []
        for kind, attribute, value, source_id in facts_by_entity.get((etype, name.casefold()), []):
            sources.append(source_id)
            if kind == "attribute":
                text += f" | {attribute} {value}"
        entities.append(
            {"key": key, "type": etype, "name": name, "participant": participant,
             "text": text, "sources": sources}
        )
    by_key = {e["key"]: e for e in entities}

    def matches(entity, item) -> bool:
        if not _types_fit(item["types"], entity["type"]):
            return False
        source = item.get("source")
        if source is not None and entity["sources"] and source not in entity["sources"]:
            return False
        if not _groups_match(item["all"], entity["text"]):
            return False
        link = item.get("link")
        if link is None:
            return True
        return any(
            frm == entity["key"]
            and relation == link["relation"]
            and to in by_key
            and _groups_match(link["all"], by_key[to]["text"])
            for frm, relation, to in link_rows
        )

    items = [
        item
        for key in keys
        for item in key["expected"]
        if item.get("source") is None or item["source"] in source_ids
    ]
    found_ids = []
    missing = []
    for item in items:
        if any(matches(e, item) for e in entities):
            found_ids.append(item["id"])
        else:
            missing.append(item["id"])

    noise_total = 0
    noise_by_item = {}
    for key in keys:
        for item in key["noise"]:
            patterns = [
                re.compile(r"(?<!\w)" + re.escape(alt.lower()) + r"(?!\w)") for alt in item["any"]
            ]
            count = 0
            for e in entities:
                low = e["name"].lower()
                if (
                    _types_fit(item["types"], e["type"])
                    and any(alt == "" or p.search(low) for alt, p in zip(item["any"], patterns))
                    and (not item.get("no_participant") or e["participant"] is None)
                    and (not item.get("single_word") or " " not in e["name"].strip())
                ):
                    count += 1
            noise_by_item[item["id"]] = count
            noise_total += count

    scope_entities = 0
    scope_matched = 0
    for key in keys:
        for scope in key.get("complete", []):
            source = scope["source"]
            if source not in source_ids:
                continue
            scoped_items = [i for i in items if i.get("source") == source]
            for e in entities:
                if _types_fit(scope["types"], e["type"]) and source in e["sources"]:
                    scope_entities += 1
                    if any(matches(e, i) for i in scoped_items):
                        scope_matched += 1

    expected = len(items)
    return {
        "expected": expected,
        "found": len(found_ids),
        "recall": len(found_ids) / expected if expected else None,
        "missing": missing,
        "found_ids": found_ids,
        "noise": noise_total,
        "noise_by_item": noise_by_item,
        "facts": len(fact_rows),
        "entities": len(entity_rows),
        "precision_entities": scope_entities,
        "precision_matched": scope_matched,
        "precision": scope_matched / scope_entities if scope_entities else None,
    }


# ---------------------------------------------------------------- disagreements

def _applying_expected(key, case_id):
    if key is None:
        return []
    return [i for i in key["expected"] if case_id in i["cases"]]


def _counts(records: list[dict]) -> dict:
    flags = len(records)
    real = sum(1 for r in records if r["label"] == "real")
    noise = sum(1 for r in records if r["label"] == "noise")
    return {
        "flags": flags,
        "real": real,
        "noise": noise,
        "unlabelled": flags - real - noise,
        "precision": real / (real + noise) if real + noise else None,
        "precision_floor": real / flags if flags else None,
    }


def _flag_match(item, flag) -> bool:
    if flag["discrepancy_id"] in item.get("ids", []):
        return True
    return (
        flag["kind"] in item["kinds"]
        and _groups_match(item["all"], flag["text"])
        and all(s in flag["sources"] for s in item.get("sources", []))
    )


def score_disagreements(db_path: str, key: dict | None, case_id: str) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    try:
        disc_rows = _read(
            con, "discrepancy",
            ["discrepancy_id", "kind", "claim_key", "observed_values", "source_ids"],
        )
        claim_rows = _read(
            con, "claim",
            ["claim_key", "entity_type", "entity_name", "subject", "target_name", "current_value"],
        )
    finally:
        con.close()

    claims = {row[0]: row[1:] for row in claim_rows}
    scored = sorted(
        (r for r in disc_rows if r[1] in SCORED_KINDS),
        key=lambda r: (SCORED_KINDS.index(r[1]), r[0]),
    )
    other_counts: dict = {}
    for r in disc_rows:
        if r[1] not in SCORED_KINDS:
            other_counts[r[1]] = other_counts.get(r[1], 0) + 1
    other = {k: other_counts[k] for k in sorted(other_counts)}

    expected_items = _applying_expected(key, case_id)
    false_alarms = [] if key is None else [
        i for i in key["false_alarms"] if i.get("cases") is None or case_id in i["cases"]
    ]

    flags = []
    for did, kind, claim_key, observed, source_ids in scored:
        values = list(claims.get(claim_key, ())) + [observed]
        text = " | ".join(str(v) for v in values if v is not None).lower()
        flag = {"discrepancy_id": did, "kind": kind, "text": text,
                "sources": source_ids.split(", ")}
        matched = [i["id"] for i in expected_items if _flag_match(i, flag)]
        if matched:
            label = "real"
        elif any(_flag_match(i, flag) for i in false_alarms):
            label = "noise"
        else:
            label = "unlabelled"
        flags.append({"discrepancy_id": did, "kind": kind, "label": label,
                      "matches": matched, "text": text, "sources": flag["sources"]})

    matched_ids = {m for f in flags for m in f["matches"]}
    missing = [i["id"] for i in expected_items if i["id"] not in matched_ids]
    expected = len(expected_items)
    found = expected - len(missing)
    return {
        "expected": expected,
        "found": found,
        "recall": found / expected if expected else None,
        "missing": missing,
        "totals": _counts(flags),
        "by_kind": {k: _counts([f for f in flags if f["kind"] == k]) for k in SCORED_KINDS},
        "flags": flags,
        "other": other,
    }


# ---------------------------------------------------------------- aggregation

def summarize(runs: list[dict], key: dict | None, case_id: str, *, digits: int | None = 4) -> dict:
    ok = [r for r in runs if r["ok"]]
    n = len(ok)

    def rnd(x):
        return x if digits is None or x is None else round(x, digits)

    def summary(values):
        vals = [v for v in values if v is not None]
        if not vals:
            return {"mean": None, "min": None, "max": None, "stdev": None}
        return {"mean": rnd(statistics.mean(vals)), "min": rnd(min(vals)),
                "max": rnd(max(vals)), "stdev": rnd(statistics.pstdev(vals))}

    ext = [r["extraction"] for r in ok]
    dis = [r["disagreements"] for r in ok]

    found_in_runs = {}
    if ok:
        for item_id in ext[0]["found_ids"] + ext[0]["missing"]:
            found_in_runs[item_id] = sum(1 for e in ext if item_id in e["found_ids"])

    id_sets = [{f["discrepancy_id"] for f in d["flags"]} for d in dis]
    union = set().union(*id_sets)
    inter = set.intersection(*id_sets) if id_sets else set()
    changed = union - inter

    first: dict = {}
    for d in dis:
        for f in d["flags"]:
            first.setdefault(f["discrepancy_id"], f)
    run_count = {i: sum(1 for s in id_sets if i in s) for i in union}
    majority = {i for i in union if run_count[i] * 2 > n}
    applying = _applying_expected(key, case_id)

    def score_set(ids):
        records = [first[i] for i in ids]
        c = _counts(records)
        c["precision"] = rnd(c["precision"])
        c["precision_floor"] = rnd(c["precision_floor"])
        matched = {m for r in records for m in r["matches"]}
        hit = sum(1 for i in applying if i["id"] in matched)
        c["recall"] = rnd(hit / len(applying)) if applying else None
        return c

    unlabelled = sorted(
        (
            {"discrepancy_id": i, "kind": first[i]["kind"], "text": first[i]["text"],
             "runs": run_count[i]}
            for i in union
            if first[i]["label"] == "unlabelled"
        ),
        key=lambda u: (SCORED_KINDS.index(u["kind"]), u["discrepancy_id"]),
    )

    return {
        "ok_runs": n,
        "extraction": {
            "recall": summary(e["recall"] for e in ext),
            "noise": summary(e["noise"] for e in ext),
            "precision": summary(e["precision"] for e in ext),
            "facts": summary(e["facts"] for e in ext),
            "entities": summary(e["entities"] for e in ext),
            "found_in_runs": found_in_runs,
        },
        "disagreements": {
            "recall": summary(d["recall"] for d in dis),
            "flags": summary(d["totals"]["flags"] for d in dis),
            "precision": summary(d["totals"]["precision"] for d in dis),
            "precision_floor": summary(d["totals"]["precision_floor"] for d in dis),
        },
        "stability": {
            "flags_seen": len(union),
            "in_every_run": len(inter),
            "changed": len(changed),
            "changed_share": rnd(len(changed) / len(union)) if union else None,
        },
        "baselines": {"every_flag": score_set(union), "majority": score_set(majority)},
        "unlabelled": unlabelled,
    }


# ---------------------------------------------------------------- main

def _parse(argv: list[str]):
    if argv[:1] != ["eval"]:
        return None
    args = argv[1:]
    opts = {}
    i = 0
    while i < len(args):
        arg = args[i]
        if arg not in _OPTIONS or arg in opts or i + 1 == len(args):
            return None
        opts[arg] = args[i + 1]
        i += 2
    runs = opts.get("--runs", "3")
    if not re.fullmatch(r"[0-9]+", runs) or not 1 <= int(runs) <= 20:
        return None
    return opts


def _fail(message: str) -> int:
    sys.stderr.write(f"factpull: {message}\n")
    return 3


def _version() -> str:
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _clock() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_build(workspace: str, repo_root: str) -> int:
    build_task = _load_dep("build-task", repo_root)
    with open(os.path.join(workspace, "build.log"), "w", encoding="utf-8") as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                code = build_task.main(["build", "--workspace", workspace], repo_root=repo_root)
            except Exception:
                traceback.print_exc(file=log)
                return 1
    return 0 if code is None else int(code)


def _read_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _pct(x) -> str:
    return "n/a" if x is None else format(100 * x, ".1f") + "%"


def _num(x) -> str:
    return "n/a" if x is None else format(x, ".1f")


def _section(title: str, header: list[str], rows: list[str]) -> list[str]:
    return [f"## {title}", ""] + (header + rows if rows else ["None."])


def _table_header(columns: list[str]) -> list[str]:
    return ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]


def _markdown(version, n, finished_at, case_results, not_scored) -> str:
    blocks = [["# Factpull evaluation"],
              [f"Factpull {version}, {n} runs per case, finished {finished_at}."]]
    failed = [
        f"{c['id']} run {r['run']} (exit {r['exit_code']})"
        for c in case_results for r in c["runs"] if not r["ok"]
    ]
    if failed:
        blocks.append(["Failed runs: " + ", ".join(failed)])

    ext_rows, dis_rows, kind_rows, vote_rows, unl_rows = [], [], [], [], []
    for c in case_results:
        cid = c["id"]
        s = c["exact"]
        ok = [r for r in c["runs"] if r["ok"]]
        e_exp = ok[0]["extraction"]["expected"] if ok else "n/a"
        d_exp = ok[0]["disagreements"]["expected"] if ok else "n/a"
        er = s["extraction"]["recall"]
        ext_rows.append(
            f"| {cid} | {e_exp} | {_pct(er['mean'])} | {_pct(er['min'])} to {_pct(er['max'])}"
            f" | {_num(s['extraction']['noise']['mean'])}"
            f" | {_pct(s['extraction']['precision']['mean'])} |"
        )
        d = s["disagreements"]
        st = s["stability"]
        dis_rows.append(
            f"| {cid} | {d_exp} | {_pct(d['recall']['mean'])} | {_num(d['flags']['mean'])}"
            f" | {_pct(d['precision']['mean'])} | {_pct(d['precision_floor']['mean'])}"
            f" | {st['changed']} of {st['flags_seen']} |"
        )
        for kind in SCORED_KINDS:
            sums = {
                f: sum(r["disagreements"]["by_kind"][kind][f] for r in ok)
                for f in ("flags", "real", "noise", "unlabelled")
            }
            if sums["flags"] > 0:
                kind_rows.append(
                    f"| {cid} | {kind} | {sums['flags']} | {sums['real']} | {sums['noise']}"
                    f" | {sums['unlabelled']} |"
                )
        for label, name in (("every flag", "every_flag"), ("majority", "majority")):
            b = s["baselines"][name]
            vote_rows.append(
                f"| {cid} | {label} | {b['flags']} | {_pct(b['recall'])} | {_pct(b['precision'])}"
                f" | {_pct(b['precision_floor'])} |"
            )
        for u in s["unlabelled"]:
            unl_rows.append(
                f"- {cid} `{u['discrepancy_id']}` {u['kind']}: {u['text']}"
                f" ({u['runs']} of {s['ok_runs']} runs)"
            )

    blocks.append(_section(
        "Fact extraction",
        _table_header(["Case", "Expected", "Recall", "Recall range", "Noise", "Precision"]),
        ext_rows))
    blocks.append(_section(
        "Disagreements",
        _table_header(["Case", "Expected", "Recall", "Flags", "Precision", "Precision floor",
                       "Changed between runs"]),
        dis_rows))
    blocks.append(_section(
        "Flags by kind",
        _table_header(["Case", "Kind", "Flags", "Real", "Noise", "Unlabelled"]),
        kind_rows))
    blocks.append(_section(
        "Majority vote",
        _table_header(["Case", "Kept", "Flags", "Recall", "Precision", "Precision floor"]),
        vote_rows))
    blocks.append(_section("Unlabelled flags", [], unl_rows))
    blocks.append(_section("Not scored", [], [f"- {e['path']}: {e['why']}" for e in not_scored]))

    lines = []
    for i, block in enumerate(blocks):
        if i:
            lines.append("")
        lines.extend(block)
    return "\n".join(lines) + "\n"


def main(argv: list[str], *, repo_root: str = ".", build=None, now=None) -> int:
    opts = _parse(argv)
    if opts is None:
        sys.stderr.write(_USAGE)
        return 3
    cases_file = opts.get("--cases", "examples/eval/cases.json")
    out = opts.get("--out", "eval-results")
    n = int(opts.get("--runs", "3"))
    cache = opts.get("--cache")

    try:
        cases = load_cases(cases_file)
    except ValueError:
        return _fail(f"cannot read cases file {cases_file}")
    selected = cases["cases"]
    if "--case" in opts:
        selected = [c for c in selected if c["id"] == opts["--case"]]
        if not selected:
            return _fail(f"no case {opts['--case']}")
    for case in selected:
        dkey = case["disagreement_key"]
        for path in case["sources"] + case["extraction_keys"] + ([] if dkey is None else [dkey]):
            if not os.path.exists(path):
                return _fail(f"{case['id']}: no file {path}")
    if cache is not None and not os.path.isdir(cache):
        return _fail(f"no cache directory {cache}")

    fp_config = _load_dep("fp-config", repo_root)
    if build is None:
        def build(workspace):
            return _default_build(workspace, repo_root)
    if now is None:
        now = _clock

    started_at = now()
    case_results = []
    all_ok = True
    for case in selected:
        cid = case["id"]
        source_ids = [f"sources/{os.path.basename(p)}" for p in case["sources"]]
        ext_keys = [_read_json(p) for p in case["extraction_keys"]]
        dkey = None if case["disagreement_key"] is None else _read_json(case["disagreement_key"])
        runs = []
        for k in range(1, n + 1):
            workspace = os.path.abspath(os.path.join(out, "work", cid, f"run-{k}"))
            if os.path.exists(workspace):
                shutil.rmtree(workspace)
            os.makedirs(os.path.join(workspace, "sources"))
            with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as f:
                f.write(fp_config.default_config_text())
            for src in case["sources"]:
                shutil.copyfile(src, os.path.join(workspace, "sources", os.path.basename(src)))
            if cache is not None:
                shutil.copytree(cache, os.path.join(workspace, ".factpull", "llm"))
            print(f"{cid} run {k}/{n}: building")
            code = build(workspace)
            db = _get(_get(fp_config.load_config(workspace), "output"), "duckdb_path")
            if code == 0 and os.path.exists(db):
                print(f"{cid} run {k}/{n}: ok")
                runs.append({
                    "run": k,
                    "ok": True,
                    "extraction": score_extraction(db, ext_keys, source_ids),
                    "disagreements": score_disagreements(db, dkey, cid),
                })
            else:
                print(f"{cid} run {k}/{n}: failed (exit {code})")
                all_ok = False
                runs.append({"run": k, "ok": False, "exit_code": code})
        case_results.append({
            "id": cid,
            "sources": source_ids,
            "runs": runs,
            "summary": summarize(runs, dkey, cid),
            "exact": summarize(runs, dkey, cid, digits=None),
        })
    finished_at = now()

    version = _version()
    results = {
        "factpull": version,
        "started_at": started_at,
        "finished_at": finished_at,
        "runs_per_case": n,
        "cases": [
            {"id": c["id"], "sources": c["sources"], "runs": c["runs"], "summary": c["summary"]}
            for c in case_results
        ],
        "not_scored": cases["not_scored"],
    }
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "results.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    with open(os.path.join(out, "results.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(_markdown(version, n, finished_at, case_results, cases["not_scored"]))
    print(f"Wrote {out}/results.json and {out}/results.md")
    return 0 if all_ok else 1
