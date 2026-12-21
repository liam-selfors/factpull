"""The `eval` verb: build sample cases repeatedly and score them against answer keys."""

import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import statistics
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone

import duckdb

SCORED_KINDS = ("value_conflict", "superseded", "contradiction", "cross_source", "dropped")

_USAGE = (
    "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] "
    "[--case ID] [--cache DIR]\n"
)
_OPTIONS = ("--cases", "--out", "--runs", "--case", "--cache")
_ID_RE = re.compile(r"[a-z0-9-]+")


# ---------------------------------------------------------------------------
# Dependency loading


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(directory) == "gen":
            return os.path.dirname(directory)
        parent = os.path.dirname(directory)
        if parent == directory:
            return directory
        directory = parent


def _load_dep(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Cases file


def load_cases(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError(f"{path}: cases must be a list")
    base = os.path.dirname(os.path.abspath(path))

    def absolute(p):
        return os.path.normpath(os.path.join(base, p))

    cases = []
    seen = set()
    for case in data["cases"]:
        if not isinstance(case, dict):
            raise ValueError(f"{path}: a case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not _ID_RE.fullmatch(case_id) or case_id in seen:
            raise ValueError(f"{path}: bad case id {case_id!r}")
        seen.add(case_id)
        sources = case.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"{path}: {case_id}: sources must be a non-empty list")
        keys = case.get("extraction_keys")
        if not isinstance(keys, list):
            raise ValueError(f"{path}: {case_id}: extraction_keys must be a list")
        dkey = case.get("disagreement_key")
        new = dict(case)
        new["sources"] = [absolute(s) for s in sources]
        new["extraction_keys"] = [absolute(k) for k in keys]
        new["disagreement_key"] = None if dkey is None else absolute(dkey)
        cases.append(new)
    result = dict(data)
    result["cases"] = cases
    result["not_scored"] = data.get("not_scored", [])
    return result


# ---------------------------------------------------------------------------
# Reading databases


def _read(con, table, columns):
    count = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = ?",
        [table],
    ).fetchone()[0]
    if not count:
        return []
    cols = ", ".join(f'"{c}"' for c in columns)
    return con.execute(f'SELECT {cols} FROM main."{table}"').fetchall()


def _groups_match(groups, text):
    lowered = text.lower()
    return all(any(alt.lower() in lowered for alt in group) for group in groups)


def _fits(types, entity_type):
    return types == ["*"] or entity_type in types


# ---------------------------------------------------------------------------
# Extraction scoring


def score_extraction(db_path, keys, source_ids):
    con = duckdb.connect(db_path, read_only=True)
    try:
        entity_rows = _read(con, "entity", ["entity_key", "entity_type", "name", "participant_id"])
        fact_rows = _read(
            con, "fact", ["entity_type", "entity_name", "kind", "attribute", "value", "source_id"]
        )
        link_rows = _read(con, "entity_link", ["from_entity_key", "relation", "to_entity_key"])
    finally:
        con.close()

    facts_by_entity = {}
    for f_type, f_name, kind, attribute, value, source_id in fact_rows:
        facts_by_entity.setdefault((f_type, f_name.casefold()), []).append(
            (kind, attribute, value, source_id)
        )

    entities = []
    for key, e_type, name, participant in entity_rows:
        text = name
        sources = []
        for kind, attribute, value, source_id in facts_by_entity.get((e_type, name.casefold()), []):
            sources.append(source_id)
            if kind == "attribute":
                text += f" | {attribute} {value}"
        entities.append(
            {"key": key, "type": e_type, "name": name, "participant": participant,
             "text": text, "sources": sources}
        )
    by_key = {e["key"]: e for e in entities}
    links = {}
    for from_key, relation, to_key in link_rows:
        links.setdefault(from_key, []).append((relation, to_key))

    def matches(entity, item):
        if not _fits(item["types"], entity["type"]):
            return False
        source = item.get("source")
        if source is not None and entity["sources"] and source not in entity["sources"]:
            return False
        if not _groups_match(item["all"], entity["text"]):
            return False
        link = item.get("link")
        if link is None:
            return True
        for relation, to_key in links.get(entity["key"], []):
            target = by_key.get(to_key)
            if (relation == link["relation"] and target is not None
                    and _groups_match(link["all"], target["text"])):
                return True
        return False

    items = [
        item
        for key in keys
        for item in key.get("expected", [])
        if item.get("source") is None or item.get("source") in source_ids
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
        for item in key.get("noise", []):
            count = 0
            for e in entities:
                if not _fits(item["types"], e["type"]):
                    continue
                lname = e["name"].lower()
                if not any(
                    alt == ""
                    or re.search(r"(?<!\w)" + re.escape(alt.lower()) + r"(?!\w)", lname)
                    for alt in item["any"]
                ):
                    continue
                if item.get("no_participant") and e["participant"] is not None:
                    continue
                if item.get("single_word") and " " in e["name"].strip():
                    continue
                count += 1
            noise_by_item[item["id"]] = count
            noise_total += count

    scoped = 0
    matched = 0
    any_scope = False
    for key in keys:
        for scope in key.get("complete", []):
            source = scope.get("source")
            if source not in source_ids:
                continue
            any_scope = True
            scope_items = [i for i in items if i.get("source") == source]
            for e in entities:
                if _fits(scope["types"], e["type"]) and source in e["sources"]:
                    scoped += 1
                    if any(matches(e, i) for i in scope_items):
                        matched += 1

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
        "precision_entities": scoped,
        "precision_matched": matched,
        "precision": matched / scoped if any_scope and scoped else None,
    }


# ---------------------------------------------------------------------------
# Disagreement scoring


def _counts(flags):
    real = sum(1 for f in flags if f["label"] == "real")
    noise = sum(1 for f in flags if f["label"] == "noise")
    unlabelled = sum(1 for f in flags if f["label"] == "unlabelled")
    total = len(flags)
    return {
        "flags": total,
        "real": real,
        "noise": noise,
        "unlabelled": unlabelled,
        "precision": real / (real + noise) if real + noise else None,
        "precision_floor": real / total if total else None,
    }


def _applying_expected(key, case_id):
    if key is None:
        return []
    return [item for item in key.get("expected", []) if case_id in item["cases"]]


def score_disagreements(db_path, key, case_id):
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
    scored = [r for r in disc_rows if r[1] in SCORED_KINDS]
    scored.sort(key=lambda r: (SCORED_KINDS.index(r[1]), r[0]))
    other_counts = {}
    for r in disc_rows:
        if r[1] not in SCORED_KINDS:
            other_counts[r[1]] = other_counts.get(r[1], 0) + 1
    other = {k: other_counts[k] for k in sorted(other_counts)}

    expected_items = _applying_expected(key, case_id)
    false_alarms = []
    if key is not None:
        false_alarms = [
            item for item in key.get("false_alarms", [])
            if "cases" not in item or case_id in item["cases"]
        ]

    def item_matches(item, flag):
        if flag["discrepancy_id"] in item.get("ids", []):
            return True
        return (
            flag["kind"] in item.get("kinds", [])
            and _groups_match(item.get("all", []), flag["text"])
            and all(s in flag["sources"] for s in item.get("sources", []))
        )

    flags = []
    for disc_id, kind, claim_key, observed, source_ids in scored:
        claim = claims.get(claim_key)
        values = (list(claim) if claim is not None else []) + [observed]
        text = " | ".join(str(v) for v in values if v is not None).lower()
        flag = {
            "discrepancy_id": disc_id,
            "kind": kind,
            "label": "unlabelled",
            "matches": [],
            "text": text,
            "sources": source_ids.split(", "),
        }
        flag["matches"] = [item["id"] for item in expected_items if item_matches(item, flag)]
        if flag["matches"]:
            flag["label"] = "real"
        elif any(item_matches(item, flag) for item in false_alarms):
            flag["label"] = "noise"
        flags.append(flag)

    matched_ids = {m for f in flags for m in f["matches"]}
    found = [item["id"] for item in expected_items if item["id"] in matched_ids]
    missing = [item["id"] for item in expected_items if item["id"] not in matched_ids]
    expected = len(expected_items)
    return {
        "expected": expected,
        "found": len(found),
        "recall": len(found) / expected if expected else None,
        "missing": missing,
        "totals": _counts(flags),
        "by_kind": {kind: _counts([f for f in flags if f["kind"] == kind]) for kind in SCORED_KINDS},
        "flags": flags,
        "other": other,
    }


# ---------------------------------------------------------------------------
# Aggregation


def _round(x):
    return None if x is None else round(x, 4)


def _summary(values):
    values = [v for v in values if v is not None]
    if not values:
        return {"mean": None, "min": None, "max": None, "stdev": None}
    return {
        "mean": round(statistics.mean(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "stdev": round(statistics.pstdev(values), 4),
    }


def summarize(runs, key, case_id):
    ok = [r for r in runs if r["ok"]]
    n = len(ok)
    ext = [r["extraction"] for r in ok]
    dis = [r["disagreements"] for r in ok]

    found_in_runs = {}
    if ext:
        for item_id in ext[0]["found_ids"] + ext[0]["missing"]:
            found_in_runs[item_id] = sum(1 for e in ext if item_id in e["found_ids"])

    id_sets = [{f["discrepancy_id"] for f in d["flags"]} for d in dis]
    union = set().union(*id_sets)
    inter = set.intersection(*id_sets) if id_sets else set()
    changed = union - inter

    first_record = {}
    for d in dis:
        for f in d["flags"]:
            first_record.setdefault(f["discrepancy_id"], f)
    run_counts = {i: sum(1 for s in id_sets if i in s) for i in union}
    majority = {i for i in union if run_counts[i] * 2 > n}
    applying = _applying_expected(key, case_id)

    def baseline(ids):
        flags = [first_record[i] for i in ids]
        c = _counts(flags)
        matched = {m for f in flags for m in f["matches"]}
        hit = sum(1 for item in applying if item["id"] in matched)
        return {
            "flags": c["flags"],
            "real": c["real"],
            "noise": c["noise"],
            "unlabelled": c["unlabelled"],
            "precision": _round(c["precision"]),
            "precision_floor": _round(c["precision_floor"]),
            "recall": _round(hit / len(applying)) if applying else None,
        }

    unlabelled = [
        {"discrepancy_id": i, "kind": first_record[i]["kind"],
         "text": first_record[i]["text"], "runs": run_counts[i]}
        for i in union
        if first_record[i]["label"] == "unlabelled"
    ]
    unlabelled.sort(key=lambda u: (SCORED_KINDS.index(u["kind"]), u["discrepancy_id"]))

    return {
        "ok_runs": n,
        "extraction": {
            "recall": _summary([e["recall"] for e in ext]),
            "noise": _summary([e["noise"] for e in ext]),
            "precision": _summary([e["precision"] for e in ext]),
            "facts": _summary([e["facts"] for e in ext]),
            "entities": _summary([e["entities"] for e in ext]),
            "found_in_runs": found_in_runs,
        },
        "disagreements": {
            "recall": _summary([d["recall"] for d in dis]),
            "flags": _summary([d["totals"]["flags"] for d in dis]),
            "precision": _summary([d["totals"]["precision"] for d in dis]),
            "precision_floor": _summary([d["totals"]["precision_floor"] for d in dis]),
        },
        "stability": {
            "flags_seen": len(union),
            "in_every_run": len(inter),
            "changed": len(changed),
            "changed_share": round(len(changed) / len(union), 4) if union else None,
        },
        "baselines": {"every_flag": baseline(union), "majority": baseline(majority)},
        "unlabelled": unlabelled,
    }


# ---------------------------------------------------------------------------
# Markdown


def _pct(x):
    return "n/a" if x is None else format(100 * x, ".1f") + "%"


def _num(x):
    return "n/a" if x is None else format(x, ".1f")


def _section(lines, title, header, rows):
    lines.append(f"## {title}")
    lines.append("")
    if rows:
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join("---" for _ in header) + " |")
        lines.extend("| " + " | ".join(str(c) for c in row) + " |" for row in rows)
    else:
        lines.append("None.")
    lines.append("")


def _markdown(results, failed):
    lines = [
        "# Factpull evaluation",
        "",
        f"Factpull {results['factpull']}, {results['runs_per_case']} runs per case, "
        f"finished {results['finished_at']}.",
        "",
    ]
    if failed:
        lines.append(
            "Failed runs: "
            + ", ".join(f"{cid} run {k} (exit {code})" for cid, k, code in failed)
        )
        lines.append("")

    ext_rows, dis_rows, kind_rows, vote_rows, unl_lines = [], [], [], [], []
    for case in results["cases"]:
        cid = case["id"]
        summary = case["summary"]
        ok = [r for r in case["runs"] if r["ok"]]
        ext = summary["extraction"]
        dis = summary["disagreements"]
        stab = summary["stability"]
        ext_rows.append([
            cid,
            ok[0]["extraction"]["expected"] if ok else "n/a",
            _pct(ext["recall"]["mean"]),
            f"{_pct(ext['recall']['min'])} to {_pct(ext['recall']['max'])}",
            _num(ext["noise"]["mean"]),
            _pct(ext["precision"]["mean"]),
        ])
        dis_rows.append([
            cid,
            ok[0]["disagreements"]["expected"] if ok else "n/a",
            _pct(dis["recall"]["mean"]),
            _num(dis["flags"]["mean"]),
            _pct(dis["precision"]["mean"]),
            _pct(dis["precision_floor"]["mean"]),
            f"{stab['changed']} of {stab['flags_seen']}",
        ])
        for kind in SCORED_KINDS:
            entries = [r["disagreements"]["by_kind"][kind] for r in ok]
            total = sum(e["flags"] for e in entries)
            if total:
                kind_rows.append([
                    cid, kind, total,
                    sum(e["real"] for e in entries),
                    sum(e["noise"] for e in entries),
                    sum(e["unlabelled"] for e in entries),
                ])
        for label, name in (("every flag", "every_flag"), ("majority", "majority")):
            b = summary["baselines"][name]
            vote_rows.append([
                cid, label, b["flags"], _pct(b["recall"]),
                _pct(b["precision"]), _pct(b["precision_floor"]),
            ])
        for u in summary["unlabelled"]:
            unl_lines.append(
                f"- {cid} `{u['discrepancy_id']}` {u['kind']}: {u['text']} "
                f"({u['runs']} of {summary['ok_runs']} runs)"
            )

    _section(lines, "Fact extraction",
             ["Case", "Expected", "Recall", "Recall range", "Noise", "Precision"], ext_rows)
    _section(lines, "Disagreements",
             ["Case", "Expected", "Recall", "Flags", "Precision", "Precision floor",
              "Changed between runs"], dis_rows)
    _section(lines, "Flags by kind",
             ["Case", "Kind", "Flags", "Real", "Noise", "Unlabelled"], kind_rows)
    _section(lines, "Majority vote",
             ["Case", "Kept", "Flags", "Recall", "Precision", "Precision floor"], vote_rows)

    lines.append("## Unlabelled flags")
    lines.append("")
    lines.extend(unl_lines or ["None."])
    lines.append("")
    lines.append("## Not scored")
    lines.append("")
    lines.extend(
        [f"- {entry['path']}: {entry['why']}" for entry in results["not_scored"]] or ["None."]
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# main


def _parse(argv):
    if not argv or argv[0] != "eval":
        return None
    opts = {}
    rest = argv[1:]
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok not in _OPTIONS or tok in opts or i + 1 >= len(rest):
            return None
        opts[tok] = rest[i + 1]
        i += 2
    runs = opts.get("--runs", "3")
    if not re.fullmatch(r"[0-9]+", runs) or not 1 <= int(runs) <= 20:
        return None
    return opts, int(runs)


def _error(message):
    sys.stderr.write(f"factpull: {message}\n")
    return 3


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _default_build(workspace, repo_root):
    build_task = _load_dep("build-task", repo_root)
    with open(os.path.join(workspace, "build.log"), "w", encoding="utf-8") as log:
        with redirect_stdout(log), redirect_stderr(log):
            try:
                result = build_task.main(
                    ["build", "--workspace", workspace], repo_root=repo_root
                )
            except Exception:
                traceback.print_exc(file=log)
                return 1
    return 0 if result is None else int(result)


def main(argv, *, repo_root=".", build=None, now=None):
    parsed = _parse(argv)
    if parsed is None:
        sys.stderr.write(_USAGE)
        return 3
    opts, n_runs = parsed
    cases_file = opts.get("--cases", "examples/eval/cases.json")
    out = opts.get("--out", "eval-results")
    wanted = opts.get("--case")
    cache = opts.get("--cache")

    try:
        cases = load_cases(cases_file)
    except ValueError:
        return _error(f"cannot read cases file {cases_file}")
    selected = cases["cases"]
    if wanted is not None:
        selected = [c for c in selected if c["id"] == wanted]
        if not selected:
            return _error(f"no case {wanted}")
    for case in selected:
        paths = list(case["sources"]) + list(case["extraction_keys"])
        if case["disagreement_key"] is not None:
            paths.append(case["disagreement_key"])
        for path in paths:
            if not os.path.isfile(path):
                return _error(f"{case['id']}: no file {path}")
    if cache is not None and not os.path.isdir(cache):
        return _error(f"no cache directory {cache}")

    if now is None:
        now = _utc_now
    if build is None:
        def build(workspace):
            return _default_build(workspace, repo_root)

    fp_config = _load_dep("fp-config", repo_root)
    started_at = now()
    case_results = []
    failed = []
    for case in selected:
        cid = case["id"]
        names = [os.path.basename(s) for s in case["sources"]]
        source_ids = ["sources/" + name for name in names]
        records = []
        for k in range(1, n_runs + 1):
            ws = os.path.abspath(os.path.join(out, "work", cid, f"run-{k}"))
            if os.path.exists(ws):
                shutil.rmtree(ws)
            os.makedirs(os.path.join(ws, "sources"))
            with open(os.path.join(ws, "factpull.toml"), "w", encoding="utf-8") as fh:
                fh.write(fp_config.default_config_text())
            for src, name in zip(case["sources"], names):
                shutil.copyfile(src, os.path.join(ws, "sources", name))
            if cache is not None:
                shutil.copytree(cache, os.path.join(ws, ".factpull", "llm"))
            print(f"{cid} run {k}/{n_runs}: building")
            code = build(ws)
            config = fp_config.load_config(ws)
            db = _get(_get(config, "output"), "duckdb_path")
            if code == 0 and os.path.exists(db):
                print(f"{cid} run {k}/{n_runs}: ok")
                keys = [_read_json(p) for p in case["extraction_keys"]]
                dkey = (
                    None if case["disagreement_key"] is None
                    else _read_json(case["disagreement_key"])
                )
                records.append({
                    "run": k,
                    "ok": True,
                    "extraction": score_extraction(db, keys, source_ids),
                    "disagreements": score_disagreements(db, dkey, cid),
                })
            else:
                print(f"{cid} run {k}/{n_runs}: failed (exit {code})")
                records.append({"run": k, "ok": False, "exit_code": code})
                failed.append((cid, k, code))
        dkey = None if case["disagreement_key"] is None else _read_json(case["disagreement_key"])
        case_results.append({
            "id": cid,
            "sources": source_ids,
            "runs": records,
            "summary": summarize(records, dkey, cid),
        })
    finished_at = now()

    results = {
        "factpull": _version(),
        "started_at": started_at,
        "finished_at": finished_at,
        "runs_per_case": n_runs,
        "cases": case_results,
        "not_scored": cases["not_scored"],
    }
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "results.json"), "w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    with open(os.path.join(out, "results.md"), "w", encoding="utf-8", newline="") as fh:
        fh.write(_markdown(results, failed))
    print(f"Wrote {out}/results.json and {out}/results.md")
    return 1 if failed else 0
