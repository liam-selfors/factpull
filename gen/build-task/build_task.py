"""The `factpull build` verb.

Reads every table, JSON, XML and log source of a workspace, builds the
model, writes it as a dmt project, has dmt compile, plan and apply it,
loads the rows and their provenance, and has dmt test them.
Conversations and documents go through the conversation pipeline.
"""

import dataclasses
import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root() or repo_root, "gen", slug)
    path = os.path.join(directory, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None:
        mod_file = getattr(mod, "__file__", None)
        if mod_file and os.path.realpath(mod_file) == real:
            return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _is_llm_error(exc):
    return any(c.__name__ == "LlmError" for c in type(exc).__mro__)


def _fail(message, code):
    print(f"factpull: {message}", file=sys.stderr)
    return code


def _dmt_failed(result, cmd):
    print(
        f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})",
        file=sys.stderr,
    )
    for d in _get(result, "diagnostics"):
        print(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}",
            file=sys.stderr,
        )
    return 1


# ---------------------------------------------------------------------------
# Rows and provenance


def _table_batch(rl, entry, profile, entity):
    fields = _get(entity, "fields")
    names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    pk_idx = [names.index(k) for k in _get(entity, "primary_key")]
    ename = _get(entity, "name")
    sid = entry["source_id"]
    columns = entry["columns"]
    pointers = entry["pointers"]
    is_log = entry["log"]
    log_idx = columns.index("log_line") if is_log else None
    suffix = f" of sheet {entry['sheet']}" if entry["sheet"] is not None else ""
    field_names = names[offset:]
    make_prov = rl.ProvenanceRow
    out_rows = []
    prov = []
    append = prov.append
    for n, row in enumerate(entry["rows"], 1):
        full = [str(n)] + list(row) if surrogate else list(row)
        out_rows.append(full)
        key = "|".join(full[i] for i in pk_idx)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            if is_log:
                loc = f"line {row[log_idx]}, field {columns[j]}"
            elif pointers is not None:
                loc = "pointer " + pointers[n - 1][j]
            else:
                loc = f"row {n}, column {columns[j]}{suffix}"
            append(make_prov(
                entity=ename, entity_key=key, field=field_names[j],
                source_id=sid, location=loc, quote=cell, confidence=1.0,
            ))
    return rl.RowBatch(
        entity=ename, columns=names, types=types, rows=out_rows, provenance=prov,
    )


# ---------------------------------------------------------------------------
# main


def main(argv, *, repo_root="."):
    args = list(argv)
    if args[:1] != ["build"]:
        return _fail("bad argument: expected 'build': " + " ".join(args), 3)
    rest = args[1:]
    start = None
    if rest:
        if len(rest) != 2 or rest[0] != "--workspace":
            return _fail("bad argument: " + " ".join(rest), 3)
        start = rest[1]

    # 1. Workspace
    fc = _load("fp-config", repo_root)
    try:
        workspace = fc.find_workspace(start if start is not None else os.getcwd())
        config = fc.load_config(workspace)
    except fc.ConfigError as e:
        return _fail(str(e), 3)
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")

    # 2. Sources
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace,
            repo_root=repo_root,
        )
    except sd.DiscoveryError as e:
        return _fail(str(e), 3)

    cp = _load("conversation-pipeline", repo_root)
    data_sources = []
    conv_sources = []
    skipped_count = 0
    for s in sorted(sources, key=lambda x: _get(x, "source_id")):
        kind = _get(s, "kind")
        if kind == "table":
            data_sources.append((s, "table"))
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS:
            data_sources.append((s, "tree"))
        elif kind == "log":
            data_sources.append((s, "log"))
        else:
            skipped_count += 1

    if not data_sources and not conv_sources:
        return _fail("no table or conversation sources found", 1)

    entries = []
    profiles = []
    table_model = None
    if data_sources:
        # 3. Tables
        tr = _load("tabular-reader", repo_root)
        trd = _load("tree-reader", repo_root)
        lr = _load("log-reader", repo_root)
        fl = _load("tree-flattener", repo_root)
        try:
            for s, kind in data_sources:
                path = _get(s, "path")
                sid = _get(s, "source_id")
                if kind == "table":
                    if os.path.splitext(path)[1].lower() == ".xlsx":
                        read = [(tr.read_table(path, sheet), sheet)
                                for sheet in tr.list_sheets(path)]
                    else:
                        read = [(tr.read_table(path), None)]
                    for t, sheet in read:
                        entries.append({
                            "name": _get(t, "name"), "columns": _get(t, "columns"),
                            "rows": _get(t, "rows"), "source_id": sid,
                            "sheet": sheet, "pointers": None, "log": False,
                        })
                    continue
                stem = os.path.splitext(os.path.basename(path))[0]
                if kind == "tree":
                    flats = fl.flatten(trd.read_tree(path), stem)
                else:
                    flats = fl.flatten(_get(lr.read_log(path), "records"), stem)
                for i, ft in enumerate(flats):
                    entries.append({
                        "name": _get(ft, "name"), "columns": _get(ft, "columns"),
                        "rows": _get(ft, "rows"), "source_id": sid, "sheet": None,
                        "pointers": _get(ft, "pointers"),
                        "log": kind == "log" and i == 0,
                    })
        except (tr.TableReadError, trd.TreeReadError, lr.LogReadError) as e:
            return _fail(str(e), 3)

        # 4. Profiles
        tp = _load("table-profiler", repo_root)
        seen = set()
        rows_by_table = {}
        for entry in entries:
            p = tp.profile_table(
                entry["name"], entry["source_id"], entry["columns"], entry["rows"],
            )
            name = _get(p, "name")
            if name in seen:
                k = 2
                while f"{name}_{k}" in seen:
                    k += 1
                name = f"{name}_{k}"
                _set(p, "name", name)
            seen.add(name)
            profiles.append(p)
            rows_by_table[name] = entry["rows"]
        inclusions = tp.find_relationships(profiles, rows_by_table)

        # 5. Model
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    # 5a. Conversations
    conv = None
    model = table_model
    if conv_sources:
        reserved = ([_get(et, "name") for et in _get(table_model, "entity_types")]
                    if table_model is not None else [])
        tables_arg = [
            {"source_id": entry["source_id"], "entity": _get(p, "name"),
             "columns": entry["columns"], "rows": entry["rows"]}
            for entry, p in zip(entries, profiles)
        ]
        factpull_dir = os.path.join(workspace, ".factpull")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none"
                else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(factpull_dir, "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(factpull_dir, "ledger"),
                now=now,
                tables=tables_arg,
                repo_root=repo_root,
            )
        except Exception as e:
            if not _is_llm_error(e):
                raise
            return _fail(f"model call failed ({_get(e, 'category')}): {e}", 1)
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            ets = list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types"))
            rels = list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships"))
            if isinstance(table_model, dict):
                model = dict(table_model, entity_types=ets, relationships=rels)
            else:
                model = dataclasses.replace(table_model, entity_types=ets, relationships=rels)

    print(
        f"Read {len(entries)} table(s) from {len(data_sources)} source(s); "
        f"skipped {skipped_count} source(s) of other kinds"
    )
    if conv is not None:
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with "
            f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
            f"{_get(conv, 'facts')} fact(s) kept, {_get(conv, 'rejected')} rejected"
        )
        if _get(conv, "rejected") != 0:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()
            ) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_n = _get(ledger, "open")
        line = f"Discrepancies: {open_n} open"
        if open_n != 0:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()
            ) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for sid, message in _get(conv, "skipped"):
            print(f"factpull: skipped {sid}: {message}", file=sys.stderr)

    # 6. Project
    dw = _load("dmt-writer", repo_root)
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url,
                     repo_root=repo_root)
    entity_types = _get(model, "entity_types")
    print(
        f"Model: {len(entity_types)} entities, "
        f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
    )

    # 7. Deploy
    dr = _load("dmt-runner", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.urlsplit(postgres_url).password or ""
    env = {"FACTPULL_PG_PASSWORD": password}
    try:
        for dmt_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dr.run_dmt(project_dir, dmt_args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                return _dmt_failed(result, dmt_args[0])
    except dr.DmtNotFound as e:
        return _fail(str(e), 3)

    # 8. Load
    rl = _load("record-loader", repo_root)
    batches = []
    if table_model is not None:
        for entry, p, et in zip(entries, profiles, _get(table_model, "entity_types")):
            batches.append(_table_batch(rl, entry, p, et))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches,
                         repo_root=repo_root)
    except rl.LoadError as e:
        return _fail(f"load failed: {e}", 1)
    for et in entity_types:
        name = _get(et, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    try:
        result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dr.DmtNotFound as e:
        return _fail(str(e), 3)
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        return _dmt_failed(result, "test")
    print("Build complete")

    # 10. State
    sd.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
