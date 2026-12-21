"""The `eval` verb: build sample cases repeatedly and score them against answer keys."""

import contextlib
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import statistics
import sys
import traceback
from datetime import datetime, timezone

import duckdb

SCORED_KINDS = ("value_conflict", "superseded", "contradiction", "cross_source", "dropped")

_USAGE = (
    "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] "
    "[--case ID] [--cache DIR]\n"
)
_OPTIONS = ("--cases", "--out", "--runs", "--case", "--cache")
_ID_RE = re.compile(r"[a-z0-9-]+")


# ---------------------------------------------------------------- dependencies

def _get(obj, name):
    return obj[name] if isinstance(obj, dict) else getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load_dep(repo_root, slug):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- cases file

def load_cases(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError(f"{path}: no list of cases")
    base = os.path.dirname(os.path.abspath(path))

    def resolve(p):
        return os.path.normpath(os.path.join(base, p))

    seen = set()
    for case in data["cases"]:
        if not (
            isinstance(case, dict)
            and isinstance(case.get("id"), str)
            and _ID_RE.fullmatch(case["id"])
            and case["id"] not in seen
            and isinstance(case.get("sources"), list)
            and case["sources"]
            and all(isinstance(p, str) for p in case["sources"])
            and isinstance(case.get("extraction_keys"), list)
            and all(isinstance(p, str) for p in case["extraction_keys"])
            and (case.get("disagreement_key") is None or isinstance(case["disagreement_key"], str))
        ):
            raise ValueError(f"{path}: bad case {case!r}")
        seen.add(case["id"])
        case["sources"] = [resolve(p) for p in case["sources"]]
        case["extraction_keys"] = [resolve(p) for p in case["extraction_keys"]]
        key = case.get("disagreement_key")
        case["disagreement_key"] = None if key is None else resolve(key)
    data["not_scored"] = data.get("not_scored", [])
    return data


# ---------------------------------------------------------------- database

def _read(con, table, columns):
    exists = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = ?",
        [table],
    ).fetchone()[0]
    if not exists:
        return []
    cols = ", ".join(f'"{c}"' for c in columns)
    rows = con.execute(f'SELECT {cols} FROM main."{table}"').fetchall()
    return [dict(zip(columns, row)) for row in rows]


def _groups_match(groups, text):
    low = text.lower()
    return all(any(alt.lower() in low for alt in group) for group in groups)


def _fits(types, entity_type):
    return types == ["*"] or entity_type in types


def _div(a, b):
    return a / b if b else None


def _round(x):
    return None if x is None else round(x, 4)


# ---------------------------------------------------------------- extraction

def score_extraction(db_path: str, keys: list, source_ids: list) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    try:
        ent_rows = _read(con, "entity", ["entity_key", "entity_type", "name", "participant_id"])
        fact_rows = _read(
            con, "fact", ["entity_type", "entity_name", "kind", "attribute", "value", "source_id"]
        )
        link_rows = _read(con, "entity_link", ["from_entity_key", "relation", "to_entity_key"])
    finally:
        con.close()

    facts_by = {}
    for f in fact_rows:
        facts_by.setdefault((f["entity_type"], f["entity_name"].casefold()), []).append(f)

    entities = []
    for e in ent_rows:
        text = e["name"]
        sources = []
        for f in facts_by.get((e["entity_type"], e["name"].casefold()), []):
            sources.append(f["source_id"])
            if f["kind"] == "attribute":
                text += f" | {f['attribute']} {f['value']}"
        entities.append(dict(e, text=text, sources=sources))

    by_key = {}
    for e in entities:
        by_key.setdefault(e["entity_key"], e)
    links_from = {}
    for row in link_rows:
        links_from.setdefault(row["from_entity_key"], []).append(row)

    def matches(ent, item):
        if not _fits(item["types"], ent["entity_type"]):
            return False
        source = item.get("source")
        if source is not None and ent["sources"] and source not in ent["sources"]:
            return False
        if not _groups_match(item["all"], ent["text"]):
            return False
        link = item.get("link")
        if link is None:
            return True
        for row in links_from.get(ent["entity_key"], []):
            if row["relation"] == link["relation"]:
                target = by_key.get(row["to_entity_key"])
                if target is not None and _groups_match(link["all"], target["text"]):
                    return True
        return False

    all_expected = [item for key in keys for item in key["expected"]]
    items = [i for i in all_expected if i.get("source") is None or i["source"] in source_ids]
    missing = [i["id"] for i in items if not any(matches(e, i) for e in entities)]
    found = len(items) - len(missing)

    noise_by_item = {}
    for key in keys:
        for item in key["noise"]:
            patterns = [
                re.compile(r"(?<!\w)" + re.escape(alt.lower()) + r"(?!\w)") for alt in item["any"]
            ]
            count = 0
            for e in entities:
                name = e["name"].lower()
                if (
                    _fits(item["types"], e["entity_type"])
                    and any(alt == "" or p.search(name) for alt, p in zip(item["any"], patterns))
                    and (not item.get("no_participant") or e["participant_id"] is None)
                    and (not item.get("single_word") or " " not in e["name"].strip())
                ):
                    count += 1
            noise_by_item[item["id"]] = count
    noise_total = sum(noise_by_item.values())

    p_entities = 0
    p_matched = 0
    for key in keys:
        for scope in key.get("complete", []):
            if scope["source"] not in source_ids:
                continue
            scoped_items = [i for i in all_expected if i.get("source") == scope["source"]]
            for e in entities:
                if _fits(scope["types"], e["entity_type"]) and scope["source"] in e["sources"]:
                    p_entities += 1
                    if any(matches(e, i) for i in scoped_items):
                        p_matched += 1

    return {
        "expected": len(items),
        "found": found,
        "recall": _div(found, len(items)),
        "missing": missing,
        "noise": noise_total,
        "noise_by_item": noise_by_item,
        "facts": len(fact_rows),
        "entities": len(ent_rows),
        "precision_entities": p_entities,
        "precision_matched": p_matched,
        "precision": _div(p_matched, p_entities),
    }


# ---------------------------------------------------------------- disagreements

def _tally(flags):
    real = sum(1 for f in flags if f["label"] == "real")
    noise = sum(1 for f in flags if f["label"] == "noise")
    unlabelled = sum(1 for f in flags if f["label"] == "unlabelled")
    return {
        "flags": len(flags),
        "real": real,
        "noise": noise,
        "unlabelled": unlabelled,
        "precision": _div(real, real + noise),
        "precision_floor": _div(real, len(flags)),
    }


def _applying_expected(key, case_id):
    if key is None:
        return []
    return [i for i in key["expected"] if case_id in i["cases"]]


def score_disagreements(db_path: str, key, case_id: str) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    try:
        disc_rows = _read(
            con, "discrepancy", ["discrepancy_id", "kind", "claim_key", "observed_values", "source_ids"]
        )
        claim_rows = _read(
            con,
            "claim",
            ["claim_key", "entity_type", "entity_name", "subject", "target_name", "current_value"],
        )
    finally:
        con.close()

    claims = {}
    for c in claim_rows:
        claims.setdefault(c["claim_key"], c)

    flag_rows = sorted(
        (d for d in disc_rows if d["kind"] in SCORED_KINDS),
        key=lambda d: (SCORED_KINDS.index(d["kind"]), d["discrepancy_id"]),
    )
    other_counts = {}
    for d in disc_rows:
        if d["kind"] not in SCORED_KINDS:
            other_counts[d["kind"]] = other_counts.get(d["kind"], 0) + 1
    other = {k: other_counts[k] for k in sorted(other_counts)}

    expected_items = _applying_expected(key, case_id)
    false_alarms = []
    if key is not None:
        false_alarms = [
            i for i in key["false_alarms"] if "cases" not in i or case_id in i["cases"]
        ]

    def item_matches(item, flag):
        if flag["discrepancy_id"] in item.get("ids", []):
            return True
        return (
            flag["kind"] in item["kinds"]
            and _groups_match(item["all"], flag["text"])
            and all(s in flag["sources"] for s in item.get("sources", []))
        )

    flags = []
    for d in flag_rows:
        claim = claims.get(d["claim_key"])
        values = []
        if claim is not None:
            values = [
                claim["entity_type"],
                claim["entity_name"],
                claim["subject"],
                claim["target_name"],
                claim["current_value"],
            ]
        values.append(d["observed_values"])
        text = " | ".join(str(v) for v in values if v is not None).lower()
        flag = {
            "discrepancy_id": d["discrepancy_id"],
            "kind": d["kind"],
            "label": "unlabelled",
            "matches": [],
            "text": text,
            "sources": d["source_ids"].split(", "),
        }
        flag["matches"] = [i["id"] for i in expected_items if item_matches(i, flag)]
        if flag["matches"]:
            flag["label"] = "real"
        elif any(item_matches(i, flag) for i in false_alarms):
            flag["label"] = "noise"
        flags.append(flag)

    matched_ids = {m for f in flags for m in f["matches"]}
    missing = [i["id"] for i in expected_items if i["id"] not in matched_ids]
    found = len(expected_items) - len(missing)

    return {
        "expected": len(expected_items),
        "found": found,
        "recall": _div(found, len(expected_items)),
        "missing": missing,
        "totals": _tally(flags),
        "by_kind": {k: _tally([f for f in flags if f["kind"] == k]) for k in SCORED_KINDS},
        "flags": flags,
        "other": other,
    }


# ---------------------------------------------------------------- aggregation

def _summary(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return dict.fromkeys(("mean", "min", "max", "stdev"))
    return {
        "mean": round(statistics.mean(vals), 4),
        "min": round(min(vals), 4),
        "max": round(max(vals), 4),
        "stdev": round(statistics.pstdev(vals), 4),
    }


def summarize(runs: list, key, case_id: str) -> dict:
    ok = [r for r in runs if r["ok"]]
    n = len(ok)
    ext = [r["extraction"] for r in ok]
    dis = [r["disagreements"] for r in ok]

    order = []
    for e in ext:
        for item_id in e["missing"]:
            if item_id not in order:
                order.append(item_id)
    found_in_runs = {i: sum(1 for e in ext if i not in e["missing"]) for i in order}

    extraction = {
        name: _summary([e[name] for e in ext])
        for name in ("recall", "noise", "precision", "facts", "entities")
    }
    extraction["found_in_runs"] = found_in_runs

    disagreements = {
        "recall": _summary([d["recall"] for d in dis]),
        "flags": _summary([d["totals"]["flags"] for d in dis]),
        "precision": _summary([d["totals"]["precision"] for d in dis]),
        "precision_floor": _summary([d["totals"]["precision_floor"] for d in dis]),
    }

    id_sets = [{f["discrepancy_id"] for f in d["flags"]} for d in dis]
    union = set().union(*id_sets)
    inter = set.intersection(*id_sets) if id_sets else set()
    changed = union - inter
    stability = {
        "flags_seen": len(union),
        "in_every_run": len(inter),
        "changed": len(changed),
        "changed_share": _round(_div(len(changed), len(union))),
    }

    records = {}
    counts = {}
    for d in dis:
        for f in d["flags"]:
            records.setdefault(f["discrepancy_id"], f)
            counts[f["discrepancy_id"]] = counts.get(f["discrepancy_id"], 0) + 1
    majority = {i for i in union if counts[i] * 2 > n}
    applying = _applying_expected(key, case_id)

    def score(ids):
        flags = [records[i] for i in ids]
        tally = _tally(flags)
        matched = {m for f in flags for m in f["matches"]}
        hit = sum(1 for i in applying if i["id"] in matched)
        tally["precision"] = _round(tally["precision"])
        tally["precision_floor"] = _round(tally["precision_floor"])
        tally["recall"] = None if n == 0 else _round(_div(hit, len(applying)))
        return tally

    def flag_order(i):
        return (SCORED_KINDS.index(records[i]["kind"]), i)

    unlabelled = [
        {
            "discrepancy_id": i,
            "kind": records[i]["kind"],
            "text": records[i]["text"],
            "runs": counts[i],
        }
        for i in sorted(union, key=flag_order)
        if records[i]["label"] == "unlabelled"
    ]

    return {
        "ok_runs": n,
        "extraction": extraction,
        "disagreements": disagreements,
        "stability": stability,
        "baselines": {"every_flag": score(union), "majority": score(majority)},
        "unlabelled": unlabelled,
    }


# ---------------------------------------------------------------- markdown

def _pct(x):
    return "n/a" if x is None else format(100 * x, ".1f") + "%"


def _cnt(x):
    return "n/a" if x is None else format(x, ".1f")


def _section(lines, title, header, rows):
    lines.append(f"## {title}")
    lines.append("")
    if rows:
        if header is not None:
            lines.append("| " + " | ".join(header) + " |")
            lines.append("| " + " | ".join("---" for _ in header) + " |")
        lines.extend(rows)
    else:
        lines.append("None.")
    lines.append("")


def _markdown(results):
    lines = [
        "# Factpull evaluation",
        "",
        f"Factpull {results['factpull']}, {results['runs_per_case']} runs per case, "
        f"finished {results['finished_at']}.",
        "",
    ]
    failed = [
        f"{c['id']} run {r['run']} (exit {r['exit_code']})"
        for c in results["cases"]
        for r in c["runs"]
        if not r["ok"]
    ]
    if failed:
        lines.append("Failed runs: " + ", ".join(failed))
        lines.append("")

    ext_rows, dis_rows, kind_rows, maj_rows, unl_rows = [], [], [], [], []
    for c in results["cases"]:
        s = c["summary"]
        ok = [r for r in c["runs"] if r["ok"]]
        first = ok[0] if ok else None
        ext_expected = "n/a" if first is None else str(first["extraction"]["expected"])
        dis_expected = "n/a" if first is None else str(first["disagreements"]["expected"])
        e = s["extraction"]
        ext_rows.append(
            f"| {c['id']} | {ext_expected} | {_pct(e['recall']['mean'])} | "
            f"{_pct(e['recall']['min'])} to {_pct(e['recall']['max'])} | "
            f"{_cnt(e['noise']['mean'])} | {_pct(e['precision']['mean'])} |"
        )
        d = s["disagreements"]
        st = s["stability"]
        dis_rows.append(
            f"| {c['id']} | {dis_expected} | {_pct(d['recall']['mean'])} | "
            f"{_cnt(d['flags']['mean'])} | {_pct(d['precision']['mean'])} | "
            f"{_pct(d['precision_floor']['mean'])} | {st['changed']} of {st['flags_seen']} |"
        )
        for kind in SCORED_KINDS:
            sums = {
                field: sum(r["disagreements"]["by_kind"][kind][field] for r in ok)
                for field in ("flags", "real", "noise", "unlabelled")
            }
            if sums["flags"] > 0:
                kind_rows.append(
                    f"| {c['id']} | {kind} | {sums['flags']} | {sums['real']} | "
                    f"{sums['noise']} | {sums['unlabelled']} |"
                )
        for label, name in (("every flag", "every_flag"), ("majority", "majority")):
            b = s["baselines"][name]
            maj_rows.append(
                f"| {c['id']} | {label} | {b['flags']} | {_pct(b['recall'])} | "
                f"{_pct(b['precision'])} | {_pct(b['precision_floor'])} |"
            )
        for u in s["unlabelled"]:
            unl_rows.append(
                f"- {c['id']} `{u['discrepancy_id']}` {u['kind']}: {u['text']} "
                f"({u['runs']} of {s['ok_runs']} runs)"
            )
    not_scored = [f"- {x['path']}: {x['why']}" for x in results["not_scored"]]

    _section(lines, "Fact extraction",
             ["Case", "Expected", "Recall", "Recall range", "Noise", "Precision"], ext_rows)
    _section(lines, "Disagreements",
             ["Case", "Expected", "Recall", "Flags", "Precision", "Precision floor",
              "Changed between runs"], dis_rows)
    _section(lines, "Flags by kind",
             ["Case", "Kind", "Flags", "Real", "Noise", "Unlabelled"], kind_rows)
    _section(lines, "Majority vote",
             ["Case", "Kept", "Flags", "Recall", "Precision", "Precision floor"], maj_rows)
    _section(lines, "Unlabelled flags", None, unl_rows)
    _section(lines, "Not scored", None, not_scored)
    lines.pop()
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main

def _parse(argv):
    if not argv or argv[0] != "eval":
        return None
    opts = {}
    rest = argv[1:]
    i = 0
    while i < len(rest):
        name = rest[i]
        if name not in _OPTIONS or name in opts or i + 1 >= len(rest):
            return None
        opts[name] = rest[i + 1]
        i += 2
    runs = opts.get("--runs", "3")
    if not re.fullmatch(r"[0-9]+", runs) or not 1 <= int(runs) <= 20:
        return None
    return opts, int(runs)


def _error(message):
    sys.stderr.write(f"factpull: {message}\n")
    return 3


def _clock():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv, *, repo_root=".", build=None, now=None):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(_USAGE)
        return 3
    opts, n = parsed
    cases_file = opts.get("--cases", "examples/eval/cases.json")
    out = opts.get("--out", "eval-results")
    only = opts.get("--case")
    cache = opts.get("--cache")

    try:
        cases = load_cases(cases_file)
    except ValueError:
        return _error(f"cannot read cases file {cases_file}")
    selected = [c for c in cases["cases"] if only is None or c["id"] == only]
    if only is not None and not selected:
        return _error(f"no case {only}")
    for case in selected:
        paths = list(case["sources"]) + list(case["extraction_keys"])
        if case["disagreement_key"] is not None:
            paths.append(case["disagreement_key"])
        for p in paths:
            if not os.path.exists(p):
                return _error(f"{case['id']}: no file {p}")
    if cache is not None and not os.path.isdir(cache):
        return _error(f"no cache directory {cache}")

    fp_config = _load_dep(repo_root, "fp-config")
    if now is None:
        now = _clock()
        now = _clock
    if build is None:
        def build(workspace):
            build_task = _load_dep(repo_root, "build-task")
            with open(os.path.join(workspace, "build.log"), "w", encoding="utf-8") as log:
                with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    try:
                        result = build_task.main(
                            ["build", "--workspace", workspace], repo_root=repo_root
                        )
                    except Exception:
                        traceback.print_exc(file=log)
                        return 1
            return int(result or 0)

    started_at = now()
    all_ok = True
    case_results = []
    for case in selected:
        case_id = case["id"]
        source_ids = ["sources/" + os.path.basename(p) for p in case["sources"]]
        ext_keys = [_read_json(p) for p in case["extraction_keys"]]
        dis_key = None if case["disagreement_key"] is None else _read_json(case["disagreement_key"])
        records = []
        for k in range(1, n + 1):
            workspace = os.path.abspath(os.path.join(out, "work", case_id, f"run-{k}"))
            if os.path.exists(workspace):
                shutil.rmtree(workspace)
            os.makedirs(os.path.join(workspace, "sources"))
            with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as f:
                f.write(fp_config.default_config_text())
            for src in case["sources"]:
                shutil.copyfile(src, os.path.join(workspace, "sources", os.path.basename(src)))
            if cache is not None:
                shutil.copytree(cache, os.path.join(workspace, ".factpull", "llm"))
            print(f"{case_id} run {k}/{n}: building")
            code = build(workspace)
            config = fp_config.load_config(workspace)
            db = _get(_get(config, "output"), "duckdb_path")
            if code == 0 and os.path.exists(db):
                print(f"{case_id} run {k}/{n}: ok")
                records.append({
                    "run": k,
                    "ok": True,
                    "extraction": score_extraction(db, ext_keys, source_ids),
                    "disagreements": score_disagreements(db, dis_key, case_id),
                })
            else:
                print(f"{case_id} run {k}/{n}: failed (exit {code})")
                all_ok = False
                records.append({"run": k, "ok": False, "exit_code": code})
        case_results.append({
            "id": case_id,
            "sources": source_ids,
            "runs": records,
            "summary": summarize(records, dis_key, case_id),
        })
    finished_at = now()

    results = {
        "factpull": _version(),
        "started_at": started_at,
        "finished_at": finished_at,
        "runs_per_case": n,
        "cases": case_results,
        "not_scored": cases["not_scored"],
    }
    os.makedirs(out, exist_ok=True)
    json_path = os.path.join(out, "results.json")
    md_path = os.path.join(out, "results.md")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(_markdown(results))
    print(f"Wrote {json_path} and {md_path}")
    return 0 if all_ok else 1
