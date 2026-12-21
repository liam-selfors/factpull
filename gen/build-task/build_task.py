"""The `factpull build` verb."""

import dataclasses
import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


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
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        root = _tool_root()
        if root is not None:
            d = os.path.join(root, "gen", slug)
    path = os.path.join(d, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    f = getattr(mod, "__file__", None)
    if f and os.path.realpath(f) == real:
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


def _combine(a, b):
    ets = list(_get(a, "entity_types")) + list(_get(b, "entity_types"))
    rels = list(_get(a, "relationships")) + list(_get(b, "relationships"))
    if isinstance(a, dict):
        out = dict(a)
        out["entity_types"] = ets
        out["relationships"] = rels
        return out
    return dataclasses.replace(a, entity_types=ets, relationships=rels)


def _err(msg):
    print(msg, file=sys.stderr)


def _dmt_failed(result, cmd):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}"
        )


def _provenance(row_cls, entity, source_id, rows, batch_rows, key_idx, offset,
                fields, source_names, loc_kind, sheet, pointers, line_idx):
    for n, (row, brow) in enumerate(zip(rows, batch_rows), 1):
        key = "|".join(brow[i] for i in key_idx)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            if loc_kind == "pointer":
                loc = f"pointer {pointers[n - 1][j]}"
            elif loc_kind == "line":
                loc = f"line {row[line_idx]}, field {source_names[j]}"
            else:
                loc = f"row {n}, column {source_names[j]}"
                if sheet is not None:
                    loc += f" of sheet {sheet}"
            yield row_cls(
                entity=entity,
                entity_key=key,
                field=fields[j + offset],
                source_id=source_id,
                location=loc,
                quote=cell,
                confidence=1.0,
            )


def main(argv, *, repo_root="."):
    if not argv or argv[0] != "build":
        _err(f"factpull: bad arguments: {' '.join(argv)}")
        return 3
    rest = list(argv[1:])
    ws_arg = None
    if rest:
        if len(rest) == 2 and rest[0] == "--workspace":
            ws_arg = rest[1]
        else:
            _err(f"factpull: bad arguments: {' '.join(rest)}")
            return 3

    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    tabular_reader = _load("tabular-reader", repo_root)
    tree_reader = _load("tree-reader", repo_root)
    tree_flattener = _load("tree-flattener", repo_root)
    log_reader = _load("log-reader", repo_root)
    table_profiler = _load("table-profiler", repo_root)
    table_modeler = _load("table-modeler", repo_root)
    conversation_pipeline = _load("conversation-pipeline", repo_root)
    dmt_writer = _load("dmt-writer", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)
    record_loader = _load("record-loader", repo_root)

    read_errors = (
        fp_config.ConfigError,
        source_discovery.DiscoveryError,
        tabular_reader.TableReadError,
        tree_reader.TreeReadError,
        log_reader.LogReadError,
    )

    try:
        # Step 1
        workspace = fp_config.find_workspace(ws_arg if ws_arg is not None else os.getcwd())
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        # Step 2
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace,
            repo_root=repo_root,
        )
        ordered = sorted(sources, key=lambda s: _get(s, "source_id"))
        data_sources = []
        conv_sources = []
        skipped = 0
        for s in ordered:
            kind = _get(s, "kind")
            ext = os.path.splitext(os.path.basename(_get(s, "path")))[1].lower()
            if kind == "table":
                data_sources.append(("table", s))
            elif conversation_pipeline.is_conversation_source(s):
                conv_sources.append(s)
            elif kind == "tree" and ext in _TREE_EXTS:
                data_sources.append(("tree", s))
            elif kind == "log":
                data_sources.append(("log", s))
            else:
                skipped += 1
        if not data_sources and not conv_sources:
            _err("factpull: no table or conversation sources found")
            return 1

        entries = []
        profiles = []
        table_model = None
        if data_sources:
            # Step 3
            for kind, s in data_sources:
                sid = _get(s, "source_id")
                path = _get(s, "path")
                base = os.path.basename(path)
                stem, ext = os.path.splitext(base)
                if kind == "table":
                    if ext.lower() == ".xlsx":
                        for sheet in tabular_reader.list_sheets(path):
                            t = tabular_reader.read_table(path, sheet)
                            entries.append({
                                "source_id": sid, "name": _get(t, "name"),
                                "columns": _get(t, "columns"), "rows": _get(t, "rows"),
                                "loc": "row", "sheet": sheet, "pointers": None,
                            })
                    else:
                        t = tabular_reader.read_table(path)
                        entries.append({
                            "source_id": sid, "name": _get(t, "name"),
                            "columns": _get(t, "columns"), "rows": _get(t, "rows"),
                            "loc": "row", "sheet": None, "pointers": None,
                        })
                else:
                    if kind == "tree":
                        tree = tree_reader.read_tree(path)
                    else:
                        tree = _get(log_reader.read_log(path), "records")
                    flats = tree_flattener.flatten(tree, stem)
                    for i, ft in enumerate(flats):
                        loc = "line" if kind == "log" and i == 0 else "pointer"
                        entries.append({
                            "source_id": sid, "name": _get(ft, "name"),
                            "columns": _get(ft, "columns"), "rows": _get(ft, "rows"),
                            "loc": loc, "sheet": None, "pointers": _get(ft, "pointers"),
                        })
            # Step 4
            seen = set()
            rows_by_table = {}
            for e in entries:
                p = table_profiler.profile_table(e["name"], e["source_id"], e["columns"], e["rows"])
                name = _get(p, "name")
                if name in seen:
                    k = 2
                    while f"{name}_{k}" in seen:
                        k += 1
                    name = f"{name}_{k}"
                    _set(p, "name", name)
                seen.add(name)
                profiles.append(p)
                rows_by_table[name] = e["rows"]
            inclusions = table_profiler.find_relationships(profiles, rows_by_table)
            # Step 5
            table_model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
    except read_errors as exc:
        _err(f"factpull: {exc}")
        return 3

    model = table_model
    conv = None
    if conv_sources:
        # Step 5a
        model_cfg = _get(config, "model")
        extract_cfg = _get(config, "extract")
        reserved = []
        if table_model is not None:
            reserved = [_get(et, "name") for et in _get(table_model, "entity_types")]
        tables = [
            {"source_id": e["source_id"], "entity": _get(p, "name"),
             "columns": e["columns"], "rows": e["rows"]}
            for e, p in zip(entries, profiles)
        ]
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = conversation_pipeline.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=now,
                tables=tables,
                repo_root=repo_root,
            )
        except Exception as exc:
            if not any(c.__name__ == "LlmError" for c in type(exc).__mro__):
                raise
            _err(f"factpull: model call failed ({_get(exc, 'category')}): {exc}")
            return 1
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)

    print(f"Read {len(entries)} table(s) from {len(data_sources)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {_get(conv, 'rejected')} rejected")
        if _get(conv, "rejected") != 0:
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        line = f"Discrepancies: {opened} open"
        if opened != 0:
            kinds = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for sid, msg in _get(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {msg}")

    # Step 6
    out = _get(config, "output")
    project_dir = _get(out, "project_dir")
    target = _get(out, "target")
    duckdb_path = _get(out, "duckdb_path")
    postgres_url = _get(out, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url,
                             repo_root=repo_root)
    print(f"Model: {len(_get(model, 'entity_types'))} entities, "
          f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # Step 7
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.urlsplit(postgres_url).password
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password) if password else ""}
    try:
        for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _dmt_failed(result, args[0])
                return 1

        # Step 8
        schema = "main" if target == "duckdb" else "public"
        batches = []
        if table_model is not None:
            for e, p, et in zip(entries, profiles, _get(table_model, "entity_types")):
                fields = [_get(f, "name") for f in _get(et, "fields")]
                types = [_get(f, "type") for f in _get(et, "fields")]
                offset = 1 if not _get(p, "primary_key") else 0
                rows = e["rows"]
                if offset:
                    batch_rows = [[str(n)] + row for n, row in enumerate(rows, 1)]
                else:
                    batch_rows = rows
                key_idx = [fields.index(k) for k in _get(et, "primary_key")]
                source_names = [_get(c, "source_name") for c in _get(p, "columns")]
                line_idx = e["columns"].index("log_line") if e["loc"] == "line" else None
                entity = _get(et, "name")
                batches.append(record_loader.RowBatch(
                    entity=entity,
                    columns=fields,
                    types=types,
                    rows=batch_rows,
                    provenance=_provenance(
                        record_loader.ProvenanceRow, entity, e["source_id"], rows,
                        batch_rows, key_idx, offset, fields, source_names,
                        e["loc"], e["sheet"], e["pointers"], line_idx,
                    ),
                ))
        if conv is not None:
            batches.extend(_get(conv, "batches"))
        try:
            counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches,
                                        repo_root=repo_root)
        except record_loader.LoadError as exc:
            _err(f"factpull: load failed: {exc}")
            return 1
        for et in _get(model, "entity_types"):
            name = _get(et, "name")
            print(f"Loaded {counts[name]} rows into {name}")

        # Step 9
        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dmt_runner.DmtNotFound as exc:
        _err(f"factpull: {exc}")
        return 3
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        _dmt_failed(result, "test")
        return 1

    # Step 10
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    print("Build complete")
    return 0
