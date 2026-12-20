"""The `factpull build` verb."""

import importlib.util
import os
import sys
import time
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _err(message):
    print(f"factpull: {message}", file=sys.stderr)


def _dmt_failed(cmd, result):
    print(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})", file=sys.stderr)
    for d in _get(result, "diagnostics"):
        print(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}",
            file=sys.stderr,
        )
    return 1


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _combine(first, second):
    entity_types = list(_get(first, "entity_types")) + list(_get(second, "entity_types"))
    relationships = list(_get(first, "relationships")) + list(_get(second, "relationships"))
    if isinstance(first, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return type(first)(entity_types=entity_types, relationships=relationships)


def _entity_batch(rl, entity, table, surrogate):
    name = _get(entity, "name")
    fields = list(_get(entity, "fields"))
    field_names = [_get(f, "name") for f in fields]
    field_types = [_get(f, "type") for f in fields]
    pk_idx = [field_names.index(k) for k in _get(entity, "primary_key")]
    offset = 1 if surrogate else 0
    columns = table["columns"]
    mode = table["mode"]
    pointers = table["pointers"]
    sheet = table["sheet"]
    source_id = table["source_id"]
    line_idx = columns.index("log_line") if mode == "line" else None
    out_rows = []
    provenance = []
    for i, row in enumerate(table["rows"]):
        n = i + 1
        built = ([str(n)] + list(row)) if surrogate else list(row)
        out_rows.append(built)
        key = "|".join(built[k] for k in pk_idx)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            if mode == "pointer":
                location = f"pointer {pointers[i][j]}"
            elif mode == "line":
                location = f"line {row[line_idx]}, field {columns[j]}"
            else:
                location = f"row {n}, column {columns[j]}"
                if sheet is not None:
                    location += f" of sheet {sheet}"
            provenance.append(
                rl.ProvenanceRow(
                    entity=name,
                    entity_key=key,
                    field=field_names[j + offset],
                    source_id=source_id,
                    location=location,
                    quote=cell,
                    confidence=1.0,
                )
            )
    return rl.RowBatch(
        entity=name,
        columns=field_names,
        types=field_types,
        rows=out_rows,
        provenance=provenance,
    )


def main(argv, *, repo_root="."):
    args = list(argv)
    if not args or args[0] != "build":
        _err("usage: factpull build [--workspace DIR]")
        return 3
    rest = args[1:]
    workspace_dir = None
    if rest:
        if rest[0] == "--workspace" and len(rest) == 2:
            workspace_dir = rest[1]
        else:
            _err("usage: factpull build [--workspace DIR]")
            return 3

    # Step 1: workspace and configuration.
    fc = _load("fp-config", repo_root)
    try:
        workspace = fc.find_workspace(workspace_dir if workspace_dir is not None else os.getcwd())
        config = fc.load_config(workspace)
    except fc.ConfigError as e:
        _err(str(e))
        return 3
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    cp = _load("conversation-pipeline", repo_root)
    try:
        sources = sd.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
        )
    except sd.DiscoveryError as e:
        _err(str(e))
        return 3

    read_sources = []
    conv_sources = []
    skipped_count = 0
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        kind = _get(source, "kind")
        if kind == "table":
            read_sources.append(("table", source))
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        elif kind == "tree" and os.path.splitext(_get(source, "path"))[1].lower() in _TREE_EXTENSIONS:
            read_sources.append(("tree", source))
        elif kind == "log":
            read_sources.append(("log", source))
        else:
            skipped_count += 1

    if not read_sources and not conv_sources:
        _err("no table or conversation sources found")
        return 1

    tables = []
    profiles = []
    table_model = None
    if read_sources:
        # Step 3: tables.
        for kind, source in read_sources:
            source_id = _get(source, "source_id")
            path = _get(source, "path")
            if kind == "table":
                tr = _load("tabular-reader", repo_root)
                try:
                    if os.path.splitext(path)[1].lower() == ".xlsx":
                        for sheet in tr.list_sheets(path):
                            t = tr.read_table(path, sheet)
                            tables.append({
                                "source_id": source_id, "name": _get(t, "name"),
                                "columns": list(_get(t, "columns")), "rows": _get(t, "rows"),
                                "mode": "row", "sheet": sheet, "pointers": None,
                            })
                    else:
                        t = tr.read_table(path)
                        tables.append({
                            "source_id": source_id, "name": _get(t, "name"),
                            "columns": list(_get(t, "columns")), "rows": _get(t, "rows"),
                            "mode": "row", "sheet": None, "pointers": None,
                        })
                except tr.TableReadError as e:
                    _err(str(e))
                    return 3
            elif kind == "tree":
                trr = _load("tree-reader", repo_root)
                tf = _load("tree-flattener", repo_root)
                try:
                    tree = trr.read_tree(path)
                except trr.TreeReadError as e:
                    _err(str(e))
                    return 3
                for ft in tf.flatten(tree, _stem(path)):
                    tables.append({
                        "source_id": source_id, "name": _get(ft, "name"),
                        "columns": list(_get(ft, "columns")), "rows": _get(ft, "rows"),
                        "mode": "pointer", "sheet": None, "pointers": _get(ft, "pointers"),
                    })
            else:
                lr = _load("log-reader", repo_root)
                tf = _load("tree-flattener", repo_root)
                try:
                    log = lr.read_log(path)
                except lr.LogReadError as e:
                    _err(str(e))
                    return 3
                flat = tf.flatten(_get(log, "records"), _stem(path))
                for index, ft in enumerate(flat):
                    tables.append({
                        "source_id": source_id, "name": _get(ft, "name"),
                        "columns": list(_get(ft, "columns")), "rows": _get(ft, "rows"),
                        "mode": "line" if index == 0 else "pointer", "sheet": None,
                        "pointers": _get(ft, "pointers"),
                    })

        # Step 4: profiles.
        tp = _load("table-profiler", repo_root)
        seen = {}
        rows_by_table = {}
        for table in tables:
            profile = tp.profile_table(table["name"], table["source_id"], table["columns"], table["rows"])
            name = _get(profile, "name")
            if name in seen:
                seen[name] += 1
                name = f"{name}_{seen[name]}"
                _set(profile, "name", name)
            else:
                seen[name] = 1
            profiles.append(profile)
            rows_by_table[name] = table["rows"]
        inclusions = tp.find_relationships(profiles, rows_by_table)

        # Step 5: model.
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    model = table_model
    conv = None
    if conv_sources:
        # Step 5a: conversations.
        reserved = []
        if table_model is not None:
            reserved = [_get(et, "name") for et in _get(table_model, "entity_types")]
        conv_tables = [
            {"source_id": t["source_id"], "entity": _get(p, "name"),
             "columns": t["columns"], "rows": t["rows"]}
            for t, p in zip(tables, profiles)
        ]
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                tables=conv_tables,
                repo_root=repo_root,
            )
        except Exception as e:
            if type(e).__name__ != "LlmError":
                raise
            _err(f"model call failed ({getattr(e, 'category')}): {e}")
            return 1
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)

    print(
        f"Read {len(tables)} table(s) from {len(read_sources)} source(s); "
        f"skipped {skipped_count} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
            f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
            f"{rejected} rejected"
        )
        if rejected != 0:
            by_reason = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_reason.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        open_text = f"{open_count} open"
        if open_count != 0:
            by_kind = _get(ledger, "open_by_kind")
            open_text += " (" + ", ".join(f"{k} {v}" for k, v in by_kind.items()) + ")"
        print(
            f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
            f"{_get(ledger, 'resolved')} resolved"
        )
        for source_id, message in _get(conv, "skipped"):
            _err(f"skipped {source_id}: {message}")

    # Step 6: project.
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    dw = _load("dmt-writer", repo_root)
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = list(_get(model, "entity_types"))
    print(
        f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships "
        f"-> {project_dir}"
    )

    # Step 7: deploy.
    dr = _load("dmt-runner", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for cmd_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        try:
            result = dr.run_dmt(project_dir, cmd_args, dmt_command=dmt_command, env=env)
        except dr.DmtNotFound as e:
            _err(str(e))
            return 3
        if not _get(result, "ok"):
            return _dmt_failed(cmd_args[0], result)

    # Step 8: load.
    rl = _load("record-loader", repo_root)
    batches = []
    if table_model is not None:
        entities = {_get(et, "name"): et for et in _get(table_model, "entity_types")}
        for table, profile in zip(tables, profiles):
            entity = entities[_get(profile, "name")]
            surrogate = not _get(profile, "primary_key")
            batches.append(_entity_batch(rl, entity, table, surrogate))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as e:
        _err(f"load failed: {e}")
        return 1
    for et in entity_types:
        name = _get(et, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    # Step 9: test.
    try:
        result = dr.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dr.DmtNotFound as e:
        _err(str(e))
        return 3
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        return _dmt_failed("test", result)
    print("Build complete")

    # Step 10: state.
    sd.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
