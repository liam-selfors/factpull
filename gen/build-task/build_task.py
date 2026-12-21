"""The `factpull build` verb."""

import dataclasses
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


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    folder = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(folder):
        folder = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(folder, name + ".py"))
    module = sys.modules.get(name)
    if module is not None and os.path.realpath(getattr(module, "__file__", None) or "") == path:
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _merged(model, entity_types, relationships):
    if isinstance(model, dict):
        return {**model, "entity_types": entity_types, "relationships": relationships}
    return dataclasses.replace(model, entity_types=entity_types, relationships=relationships)


def _fail(code, message):
    print(f"factpull: {message}", file=sys.stderr)
    return code


def _sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirs, files in os.walk(ledger_dir):
        for fname in files:
            full = os.path.join(dirpath, fname)
            if os.path.isfile(full):
                entries.append((os.path.relpath(full, ledger_dir).replace(os.sep, "/"), full))
    digest = hashlib.sha256()
    for rel, full in sorted(entries):
        digest.update(f"{rel}\n{_sha256_file(full)}\n".encode("utf-8"))
    return digest.hexdigest()


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _up_to_date(sd, sources, ws, config):
    state_path = os.path.join(ws, ".factpull", "state.json")
    build_path = os.path.join(ws, ".factpull", "build.json")
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    try:
        with open(build_path, "rb") as fh:
            info = json.loads(fh.read())
    except ValueError:
        return False
    keys = ("config_sha256", "factpull", "ledger_sha256")
    if not isinstance(info, dict) or not all(isinstance(info.get(k), str) for k in keys):
        return False
    output = _get(config, "output")
    return (
        info["config_sha256"] == _sha256_file(os.path.join(ws, "factpull.toml"))
        and info["ledger_sha256"] == _ledger_hash(os.path.join(ws, ".factpull", "ledger"))
        and info["factpull"] == _version()
        and (_get(output, "target") != "duckdb" or os.path.exists(_get(output, "duckdb_path")))
    )


def _table(source_id, t, mode, sheet=None):
    return {
        "source_id": source_id,
        "name": _get(t, "name"),
        "columns": _get(t, "columns"),
        "rows": _get(t, "rows"),
        "mode": mode,
        "sheet": sheet,
        "lines": _get(t, "lines") if mode in ("line", "excel") else None,
        "pointers": _get(t, "pointers") if mode in ("pointer", "log") else None,
    }


def _read_source(source, tr, trr, lr, tf):
    kind = _get(source, "kind")
    path = _get(source, "path")
    sid = _get(source, "source_id")
    stem = os.path.splitext(os.path.basename(path))[0]
    if kind == "table":
        if os.path.splitext(path)[1].lower() == ".xlsx":
            return [_table(sid, tr.read_table(path, sheet), "excel", sheet) for sheet in tr.list_sheets(path)]
        return [_table(sid, tr.read_table(path), "line")]
    if kind == "tree":
        return [_table(sid, f, "pointer") for f in tf.flatten(trr.read_tree(path), stem)]
    flats = tf.flatten(_get(lr.read_log(path), "records"), stem)
    return [_table(sid, f, "log" if i == 0 else "pointer") for i, f in enumerate(flats)]


def _locator(t):
    mode = t["mode"]
    cols = t["columns"]
    if mode == "line":
        lines = t["lines"]
        return lambda i, j: f"line {lines[i]}, column {cols[j]}"
    if mode == "excel":
        lines = t["lines"]
        sheet = t["sheet"]
        return lambda i, j: f"row {lines[i]}, column {cols[j]} of sheet {sheet}"
    if mode == "log":
        rows = t["rows"]
        idx = cols.index("log_line")
        return lambda i, j: f"line {rows[i][idx]}, field {cols[j]}"
    pointers = t["pointers"]
    return lambda i, j: f"pointer {pointers[i][j]}"


def _provenance(row_cls, table, entity, fields, key_idx):
    source_id = table["source_id"]
    loc = _locator(table)
    for i, row in enumerate(table["rows"]):
        key = str(i + 1) if key_idx is None else "|".join(row[k] for k in key_idx)
        for j, cell in enumerate(row):
            if cell is not None:
                yield row_cls(
                    entity=entity,
                    entity_key=key,
                    field=fields[j],
                    source_id=source_id,
                    location=loc(i, j),
                    quote=cell,
                    confidence=1.0,
                )


def _table_batches(rl, tables, entity_types):
    batches = []
    for t, et in zip(tables, entity_types):
        entity = _get(et, "name")
        fields = _get(et, "fields")
        names = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        rows = t["rows"]
        if not _get(t["profile"], "primary_key"):
            batch_rows = [[str(i)] + row for i, row in enumerate(rows, 1)]
            cell_fields = names[1:]
            key_idx = None
        else:
            batch_rows = rows
            cell_fields = names
            key_idx = [names.index(k) for k in _get(et, "primary_key")]
        batches.append(
            rl.RowBatch(
                entity=entity,
                columns=names,
                types=types,
                rows=batch_rows,
                provenance=_provenance(rl.ProvenanceRow, t, entity, cell_fields, key_idx),
            )
        )
    return batches


def _report(result, name):
    print(f"factpull: dmt {name} failed (exit {_get(result, 'exit_code')})", file=sys.stderr)
    diagnostics = _get(result, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            print(
                f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                f"{_get(d, 'code')}: {_get(d, 'message')}",
                file=sys.stderr,
            )
    else:
        text = _get(result, "stderr") + "\n" + _get(result, "stdout")
        lines = [line for line in text.splitlines() if line.strip()]
        for line in lines[-20:]:
            print("  " + line, file=sys.stderr)


def main(argv, *, repo_root="."):
    workspace_arg = None
    force = False
    rest = list(argv[1:])
    while rest:
        arg = rest.pop(0)
        if arg == "--force":
            force = True
        elif arg == "--workspace" and rest:
            workspace_arg = rest.pop(0)
        else:
            return _fail(3, f"unexpected argument: {arg}")

    # 1. Workspace
    fp_config = _load("fp-config", repo_root)
    try:
        ws = fp_config.find_workspace(workspace_arg or os.getcwd())
        config = fp_config.load_config(ws)
    except fp_config.ConfigError as e:
        return _fail(3, str(e))
    run_dir = os.path.join(ws, ".factpull")

    # 2. Sources
    sd = _load("source-discovery", repo_root)
    src_cfg = _get(config, "sources")
    try:
        sources = sd.discover(_get(src_cfg, "paths"), _get(src_cfg, "exclude"), ws, repo_root=repo_root)
    except sd.DiscoveryError as e:
        return _fail(3, str(e))

    cp = _load("conversation-pipeline", repo_root)
    data_sources = []
    conv_sources = []
    skipped = 0
    for s in sorted(sources, key=lambda s: _get(s, "source_id")):
        kind = _get(s, "kind")
        if kind == "table":
            data_sources.append(s)
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "log" or (
            kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS
        ):
            data_sources.append(s)
        else:
            skipped += 1
    if not data_sources and not conv_sources:
        return _fail(1, "no table or conversation sources found")

    # 2a. Up to date
    if not force and _up_to_date(sd, sources, ws, config):
        print("Nothing changed since the last build")
        return 0

    # 3-5. Tables, profiles, model
    tables = []
    table_model = None
    if data_sources:
        tr = _load("tabular-reader", repo_root)
        trr = _load("tree-reader", repo_root)
        lr = _load("log-reader", repo_root)
        tf = _load("tree-flattener", repo_root)
        try:
            for s in data_sources:
                tables.extend(_read_source(s, tr, trr, lr, tf))
        except (tr.TableReadError, trr.TreeReadError, lr.LogReadError) as e:
            return _fail(3, str(e))

        tp = _load("table-profiler", repo_root)
        tm = _load("table-modeler", repo_root)
        profiles = []
        used = set()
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
            t["profile"] = p
            t["entity"] = name
            profiles.append(p)
        inclusions = tp.find_relationships(profiles, {t["entity"]: t["rows"] for t in tables})
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # 5a. Conversations
    conv = None
    parts = [] if table_model is None else [table_model]
    if conv_sources:
        llm = _load("llm-client", repo_root)
        model_cfg = _get(config, "model")
        extract_cfg = _get(config, "extract")
        reserved = [] if table_model is None else [_get(et, "name") for et in _get(table_model, "entity_types")]
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(run_dir, "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(run_dir, "ledger"),
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=[
                    {"source_id": t["source_id"], "entity": t["entity"], "columns": t["columns"], "rows": t["rows"]}
                    for t in tables
                ],
                repo_root=repo_root,
            )
        except llm.LlmError as e:
            return _fail(1, f"model call failed ({getattr(e, 'category')}): {e}")
        parts.append(_get(conv, "model"))

    entity_types = [et for m in parts for et in _get(m, "entity_types")]
    relationships = [r for m in parts for r in _get(m, "relationships")]
    model = _merged(parts[0], entity_types, relationships)

    print(
        f"Read {len(tables)} table(s) from {len(data_sources)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} message(s) "
            f"from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, {rejected} rejected"
        )
        if rejected:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        open_text = f"{open_count} open"
        if open_count:
            open_text += " (" + ", ".join(f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        print(
            f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        )
        for item in _get(conv, "skipped"):
            print(f"factpull: skipped {item[0]}: {item[1]}", file=sys.stderr)

    # 6. Project
    dw = _load("dmt-writer", repo_root)
    output = _get(config, "output")
    target = _get(output, "target")
    project_dir = _get(output, "project_dir")
    duckdb_path = _get(output, "duckdb_path")
    pg_url = _get(output, "postgres_url")
    next_path = duckdb_path + ".next"
    if target == "duckdb":
        for p in (next_path, next_path + ".wal"):
            if os.path.exists(p):
                os.remove(p)
        db_path = next_path
        schema = "main"
    else:
        db_path = duckdb_path
        schema = "public"
    dw.write_project(model, project_dir, target, db_path, pg_url, repo_root=repo_root)
    print(f"Model: {len(entity_types)} entities, {len(relationships)} relationships -> {project_dir}")

    def abandon():
        if target == "duckdb":
            for p in (next_path, next_path + ".wal"):
                if os.path.exists(p):
                    os.remove(p)
            dw.write_project(model, project_dir, target, duckdb_path, pg_url, repo_root=repo_root)

    # 7-8. Deploy and load
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(urllib.parse.urlsplit(pg_url).password or "")}
    try:
        for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                abandon()
                _report(result, args[0])
                return 1
        batches = []
        if table_model is not None:
            batches = _table_batches(rl, tables, _get(table_model, "entity_types"))
        if conv is not None:
            batches.extend(_get(conv, "batches"))
        counts = rl.load(target, db_path, pg_url, schema, batches, repo_root=repo_root)
    except dr.DmtNotFound as e:
        abandon()
        return _fail(3, str(e))
    except rl.LoadError as e:
        abandon()
        return _fail(1, f"load failed: {e}")
    for et in entity_types:
        name = _get(et, "name")
        print(f"Loaded {_get(counts, name)} rows into {name}")

    # 9. Test
    test = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    test_out = _get(test, "stdout")
    sys.stdout.write(test_out)
    if test_out and not test_out.endswith("\n"):
        sys.stdout.write("\n")

    # 9a. Swap
    if target == "duckdb":
        wal = duckdb_path + ".wal"
        if os.path.exists(wal):
            os.remove(wal)
        os.replace(next_path, duckdb_path)
        if os.path.exists(next_path + ".wal"):
            os.replace(next_path + ".wal", wal)
        dw.write_project(model, project_dir, target, duckdb_path, pg_url, repo_root=repo_root)

    if not _get(test, "ok"):
        print("Build finished with failing tests")
        _report(test, "test")
        return 1

    # 10. State
    sd.save_state(sources, os.path.join(run_dir, "state.json"))
    info = {
        "config_sha256": _sha256_file(os.path.join(ws, "factpull.toml")),
        "factpull": _version(),
        "ledger_sha256": _ledger_hash(os.path.join(run_dir, "ledger")),
    }
    with open(os.path.join(run_dir, "build.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print("Build complete")
    return 0
