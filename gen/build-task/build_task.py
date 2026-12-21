"""The `factpull build` verb."""

import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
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


def _g(obj, *names):
    for name in names:
        obj = _get(obj, name)
    return obj


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


# ---------------------------------------------------------------- helpers

def _fail(message, code):
    print(f"factpull: {message}", file=sys.stderr)
    return code


def _sha_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirs, files in os.walk(ledger_dir):
        for fn in files:
            full = os.path.join(dirpath, fn)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    h = hashlib.sha256()
    for rel, full in sorted(entries):
        h.update(f"{rel}\n{_sha_file(full)}\n".encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _up_to_date(sd, sources, workspace, config):
    fp_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    try:
        with open(build_path, encoding="utf-8") as f:
            data = json.load(f)
    except ValueError:
        return False
    keys = ("config_sha256", "factpull", "ledger_sha256")
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in keys):
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    output = _get(config, "output")
    return (
        data["config_sha256"] == _sha_file(os.path.join(workspace, "factpull.toml"))
        and data["ledger_sha256"] == _ledger_hash(os.path.join(fp_dir, "ledger"))
        and data["factpull"] == _factpull_version()
        and (_get(output, "target") != "duckdb" or os.path.exists(_get(output, "duckdb_path")))
    )


def _is_llm_error(exc):
    return any(c.__name__ == "LlmError" for c in type(exc).__mro__)


def _report_dmt(result, args):
    print(f"factpull: dmt {args[0]} failed (exit {_get(result, 'exit_code')})", file=sys.stderr)
    for d in _get(result, "diagnostics"):
        print(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}",
            file=sys.stderr,
        )


def _combine(a, b):
    return type(a)(
        entity_types=list(_get(a, "entity_types")) + list(_get(b, "entity_types")),
        relationships=list(_get(a, "relationships")) + list(_get(b, "relationships")),
    )


# ---------------------------------------------------------------- reading

def _tabular(source_id, table, sheet):
    columns = _get(table, "columns")
    lines = _get(table, "lines")
    if sheet is None:
        def locate(i, j, row):
            return f"line {lines[i]}, column {columns[j]}"
    else:
        def locate(i, j, row):
            return f"row {lines[i]}, column {columns[j]} of sheet {sheet}"
    return {"source_id": source_id, "name": _get(table, "name"), "columns": columns,
            "rows": _get(table, "rows"), "locate": locate}


def _flat(source_id, table, log_first):
    columns = _get(table, "columns")
    pointers = _get(table, "pointers")
    if log_first:
        k = columns.index("log_line")

        def locate(i, j, row):
            return f"line {row[k]}, field {columns[j]}"
    else:
        def locate(i, j, row):
            return f"pointer {pointers[i][j]}"
    return {"source_id": source_id, "name": _get(table, "name"), "columns": columns,
            "rows": _get(table, "rows"), "locate": locate}


def _read_source(source, tr, trd, tf, lr):
    sid = _get(source, "source_id")
    path = _get(source, "path")
    kind = _get(source, "kind")
    stem, ext = os.path.splitext(os.path.basename(path))
    if kind == "table":
        if ext.lower() == ".xlsx":
            return [_tabular(sid, tr.read_table(path, sheet), sheet) for sheet in tr.list_sheets(path)]
        return [_tabular(sid, tr.read_table(path), None)]
    if kind == "tree":
        return [_flat(sid, t, False) for t in tf.flatten(trd.read_tree(path), stem)]
    flat = tf.flatten(_get(lr.read_log(path), "records"), stem)
    return [_flat(sid, t, k == 0) for k, t in enumerate(flat)]


# ---------------------------------------------------------------- batches

def _provenance(rl, entity, columns, offset, key_idx, rows, table):
    sid = table["source_id"]
    locate = table["locate"]
    for i, (brow, trow) in enumerate(zip(rows, table["rows"])):
        key = "|".join(brow[k] for k in key_idx)
        for j, cell in enumerate(trow):
            if cell is not None:
                yield rl.ProvenanceRow(
                    entity=entity, entity_key=key, field=columns[j + offset],
                    source_id=sid, location=locate(i, j, trow), quote=cell, confidence=1.0,
                )


def _batch(rl, entity, profile, table):
    ename = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    offset = 0
    rows = table["rows"]
    if not _get(profile, "primary_key"):
        offset = 1
        rows = [[str(i + 1)] + list(row) for i, row in enumerate(rows)]
    key_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    return rl.RowBatch(
        entity=ename, columns=columns, types=types, rows=rows,
        provenance=_provenance(rl, ename, columns, offset, key_idx, rows, table),
    )


# ---------------------------------------------------------------- main

def main(argv, *, repo_root="."):
    force = False
    start = None
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--force":
            force = True
        elif a == "--workspace" and i + 1 < len(args):
            start = args[i + 1]
            i += 1
        else:
            return _fail(f"bad argument: {a}", 3)
        i += 1

    # 1. Workspace
    fc = _load("fp-config", repo_root)
    try:
        workspace = fc.find_workspace(start if start is not None else os.getcwd())
        config = fc.load_config(workspace)
    except fc.ConfigError as exc:
        return _fail(str(exc), 3)
    fp_dir = os.path.join(workspace, ".factpull")
    output = _get(config, "output")

    # 2. Sources
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    try:
        sources = sd.discover(_g(config, "sources", "paths"), _g(config, "sources", "exclude"),
                              workspace, repo_root=repo_root)
    except sd.DiscoveryError as exc:
        return _fail(str(exc), 3)
    readable, conversations, other = [], [], 0
    for s in sources:
        kind = _get(s, "kind")
        if cp.is_conversation_source(s):
            conversations.append(s)
        elif kind in ("table", "log") or (
            kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS
        ):
            readable.append(s)
        else:
            other += 1
    if not readable and not conversations:
        return _fail("no table or conversation sources found", 1)

    # 2a. Up to date
    if not force and _up_to_date(sd, sources, workspace, config):
        print("Nothing changed since the last build")
        return 0

    # 3-5. Tables, profiles, model
    readable.sort(key=lambda s: _get(s, "source_id"))
    tables, profiles, table_model = [], [], None
    if readable:
        tr = _load("tabular-reader", repo_root)
        trd = _load("tree-reader", repo_root)
        tf = _load("tree-flattener", repo_root)
        lr = _load("log-reader", repo_root)
        try:
            for s in readable:
                tables.extend(_read_source(s, tr, trd, tf, lr))
        except (tr.TableReadError, trd.TreeReadError, lr.LogReadError) as exc:
            return _fail(str(exc), 3)
        tp = _load("table-profiler", repo_root)
        used = set()
        rows_by_table = {}
        for t in tables:
            p = tp.profile_table(t["name"], t["source_id"], t["columns"], t["rows"])
            name = _get(p, "name")
            if name in used:
                n = 2
                while tp.shorten_name(f"{name}_{n}") in used:
                    n += 1
                name = tp.shorten_name(f"{name}_{n}")
                _set(p, "name", name)
            used.add(name)
            rows_by_table[name] = t["rows"]
            profiles.append(p)
        inclusions = tp.find_relationships(profiles, rows_by_table)
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # 5a. Conversations
    conv = None
    if conversations:
        reserved = [] if table_model is None else [
            _get(e, "name") for e in _get(table_model, "entity_types")]
        extract = _get(config, "extract")
        model_cfg = _get(config, "model")
        try:
            conv = cp.build_conversations(
                conversations,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(fp_dir, "llm"),
                max_chars=_get(extract, "chunk_chars"),
                min_confidence=_get(extract, "min_confidence"),
                reserved=reserved,
                passes=_get(extract, "passes"),
                ledger_dir=os.path.join(fp_dir, "ledger"),
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=[{"source_id": t["source_id"], "entity": _get(p, "name"),
                         "columns": t["columns"], "rows": t["rows"]}
                        for t, p in zip(tables, profiles)],
                repo_root=repo_root,
            )
        except Exception as exc:
            if not _is_llm_error(exc):
                raise
            return _fail(f"model call failed ({exc.category}): {exc}", 1)

    if table_model is None:
        model = _get(conv, "model")
    elif conv is None:
        model = table_model
    else:
        model = _combine(table_model, _get(conv, "model"))

    print(f"Read {len(tables)} table(s) from {len(readable)} source(s); "
          f"skipped {other} source(s) of other kinds")
    if conv is not None:
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {_get(conv, 'rejected')} rejected")
        if _get(conv, "rejected") != 0:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        open_text = f"{opened} open"
        if opened != 0:
            open_text += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        print(f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
              f"{_get(ledger, 'resolved')} resolved")
        for source_id, message in _get(conv, "skipped"):
            print(f"factpull: skipped {source_id}: {message}", file=sys.stderr)

    # 6. Project
    target = _get(output, "target")
    project_dir = _get(output, "project_dir")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    dw = _load("dmt-writer", repo_root)
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    print(f"Model: {len(_get(model, 'entity_types'))} entities, "
          f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # 7. Deploy
    dr = _load("dmt-runner", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    try:
        for dmt_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dr.run_dmt(project_dir, dmt_args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _report_dmt(result, dmt_args)
                return 1
    except dr.DmtNotFound as exc:
        return _fail(str(exc), 3)

    # 8. Load
    rl = _load("record-loader", repo_root)
    batches = []
    if table_model is not None:
        batches = [_batch(rl, e, p, t)
                   for e, p, t in zip(_get(table_model, "entity_types"), profiles, tables)]
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as exc:
        return _fail(f"load failed: {exc}", 1)
    for e in _get(model, "entity_types"):
        name = _get(e, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    try:
        result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dr.DmtNotFound as exc:
        return _fail(str(exc), 3)
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        _report_dmt(result, ["test"])
        return 1

    # 10. State
    sd.save_state(sources, os.path.join(fp_dir, "state.json"))
    record = {
        "config_sha256": _sha_file(os.path.join(workspace, "factpull.toml")),
        "factpull": _factpull_version(),
        "ledger_sha256": _ledger_hash(os.path.join(fp_dir, "ledger")),
    }
    with open(os.path.join(fp_dir, "build.json"), "wb") as f:
        f.write((json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print("Build complete")
    return 0
