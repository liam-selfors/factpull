"""The `factpull build` verb: read sources, model them, deploy with dmt, load and test."""

import dataclasses
import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")
_USAGE = "usage: factpull build [--workspace DIR]"


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(directory) == "gen":
            return os.path.dirname(directory)
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, module_name + ".py"))
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _replace(obj, **changes):
    if isinstance(obj, dict):
        return {**obj, **changes}
    return dataclasses.replace(obj, **changes)


def _err(text):
    print(text, file=sys.stderr, flush=True)


def _out(text):
    print(text, flush=True)


def _dmt_failed(result):
    _err(f"factpull: dmt {_get(result, 'args')[0]} failed (exit {_get(result, 'exit_code')})")
    for diag in _get(result, "diagnostics"):
        _err(
            f"  {_get(diag, 'path')}:{_get(diag, 'line')}: "
            f"{_get(diag, 'severity')} {_get(diag, 'code')}: {_get(diag, 'message')}"
        )


def _is_llm_error(error):
    return any(cls.__name__ == "LlmError" for cls in type(error).__mro__)


def main(argv, *, repo_root="."):
    rest = list(argv[1:])
    if list(argv[:1]) != ["build"] or not (rest == [] or (len(rest) == 2 and rest[0] == "--workspace")):
        _err(f"factpull: {_USAGE}")
        return 3
    start = rest[1] if rest else os.getcwd()

    mods = {
        slug: _load(slug, repo_root)
        for slug in (
            "fp-config", "source-discovery", "conversation-pipeline", "tabular-reader",
            "tree-reader", "tree-flattener", "log-reader", "table-profiler",
            "table-modeler", "dmt-writer", "dmt-runner", "record-loader",
        )
    }
    errors = (
        mods["fp-config"].ConfigError,
        mods["source-discovery"].DiscoveryError,
        mods["tabular-reader"].TableReadError,
        mods["tree-reader"].TreeReadError,
        mods["log-reader"].LogReadError,
        mods["dmt-runner"].DmtNotFound,
    )
    try:
        return _build(mods, start, repo_root)
    except errors as error:
        _err(f"factpull: {error}")
        return 3


def _build(mods, start, repo_root):
    fp_config = mods["fp-config"]
    discovery = mods["source-discovery"]
    pipeline = mods["conversation-pipeline"]
    tabular = mods["tabular-reader"]
    flattener = mods["tree-flattener"]
    profiler = mods["table-profiler"]
    runner = mods["dmt-runner"]
    loader = mods["record-loader"]

    # Step 1: workspace and configuration.
    config = fp_config.load_config(fp_config.find_workspace(start))
    workspace = _get(config, "workspace")
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # Step 2: sources.
    sources = discovery.discover(
        _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
    )
    readable = []
    conversation_sources = []
    skipped_count = 0
    for source in sources:
        kind = _get(source, "kind")
        if kind == "table":
            readable.append(source)
        elif pipeline.is_conversation_source(source):
            conversation_sources.append(source)
        elif kind == "tree" and os.path.splitext(_get(source, "path"))[1].lower() in _TREE_EXTENSIONS:
            readable.append(source)
        elif kind == "log":
            readable.append(source)
        else:
            skipped_count += 1
    if not readable and not conversation_sources:
        _err("factpull: no table or conversation sources found")
        return 1
    readable.sort(key=lambda s: _get(s, "source_id"))

    # Step 3: tables.
    tables = []
    for source in readable:
        kind = _get(source, "kind")
        path = _get(source, "path")
        stem = os.path.splitext(os.path.basename(path))[0]
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular.list_sheets(path):
                    table = tabular.read_table(path, sheet)
                    tables.append(_table(source, table, None, "row", f" of sheet {sheet}"))
            else:
                table = tabular.read_table(path)
                tables.append(_table(source, table, None, "row", ""))
        elif kind == "tree":
            tree = mods["tree-reader"].read_tree(path)
            for flat in flattener.flatten(tree, stem):
                tables.append(_table(source, flat, _get(flat, "pointers"), "pointer", ""))
        else:
            records = _get(mods["log-reader"].read_log(path), "records")
            for index, flat in enumerate(flattener.flatten(records, stem)):
                mode = "line" if index == 0 else "pointer"
                tables.append(_table(source, flat, _get(flat, "pointers"), mode, ""))

    table_model = None
    batches = []
    profiles = []
    if readable:
        # Step 4: profiles.
        used = set()
        rows_by_table = {}
        for table in tables:
            profile = profiler.profile_table(
                table["name"], _get(table["source"], "source_id"), table["columns"], table["rows"]
            )
            name = _get(profile, "name")
            if name in used:
                n = 2
                while f"{name}_{n}" in used:
                    n += 1
                name = f"{name}_{n}"
                profile = _replace(profile, name=name)
            used.add(name)
            profiles.append(profile)
            rows_by_table[name] = table["rows"]
        inclusions = profiler.find_relationships(profiles, rows_by_table)

        # Step 5: model.
        table_model = mods["table-modeler"].build_model(profiles, inclusions, repo_root=repo_root)
        for table, profile, entity in zip(tables, profiles, _get(table_model, "entity_types")):
            batches.append(_batch(loader, table, profile, entity))

    model = table_model
    reserved = [] if table_model is None else [_get(e, "name") for e in _get(table_model, "entity_types")]

    # Step 5a: conversations.
    conv = None
    if conversation_sources:
        provider = _get(model_cfg, "provider")
        try:
            conv = pipeline.build_conversations(
                conversation_sources,
                model=None if provider == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=[
                    {
                        "source_id": _get(table["source"], "source_id"),
                        "entity": _get(profile, "name"),
                        "columns": table["columns"],
                        "rows": table["rows"],
                    }
                    for table, profile in zip(tables, profiles)
                ],
                repo_root=repo_root,
            )
        except Exception as error:
            if not _is_llm_error(error):
                raise
            _err(f"factpull: model call failed ({_get(error, 'category')}): {error}")
            return 1
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = _replace(
                table_model,
                entity_types=list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types")),
                relationships=list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships")),
            )
        batches.extend(_get(conv, "batches"))

    _out(
        f"Read {len(tables)} table(s) from {len(readable)} source(s); "
        f"skipped {skipped_count} source(s) of other kinds"
    )
    if conv is not None:
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} message(s) "
            f"from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
            f"{_get(conv, 'rejected')} rejected"
        )
        if _get(conv, "rejected") != 0:
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count != 0:
            kinds = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        _out(line)
        for source_id, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # Step 6: project.
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    mods["dmt-writer"].write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = _get(model, "entity_types")
    _out(
        f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships -> {project_dir}"
    )

    # Step 7: deploy.
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _dmt_failed(result)
            return 1

    # Step 8: load.
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = loader.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except loader.LoadError as error:
        _err(f"factpull: load failed: {error}")
        return 1
    for entity in entity_types:
        name = _get(entity, "name")
        _out(f"Loaded {counts.get(name, 0)} rows into {name}")

    # Step 9: test.
    result = runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _dmt_failed(result)
        return 1

    # Step 10: state.
    discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    _out("Build complete")
    return 0


def _table(source, table, pointers, mode, suffix):
    return {
        "source": source,
        "name": _get(table, "name"),
        "columns": list(_get(table, "columns")),
        "rows": _get(table, "rows"),
        "pointers": pointers,
        "mode": mode,
        "suffix": suffix,
    }


def _batch(loader, table, profile, entity):
    entity_name = _get(entity, "name")
    fields = _get(entity, "fields")
    names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    cell_fields = names[1:] if surrogate else names
    pk_index = [names.index(k) for k in _get(entity, "primary_key")]
    source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
    source_id = _get(table["source"], "source_id")
    mode = table["mode"]
    suffix = table["suffix"]
    pointers = table["pointers"]
    log_index = table["columns"].index("log_line") if mode == "line" else None

    rows = []
    provenance = []
    for number, row in enumerate(table["rows"], 1):
        full = [str(number), *row] if surrogate else list(row)
        key = "|".join(full[i] for i in pk_index)
        rows.append(full)
        for c, cell in enumerate(row):
            if cell is None:
                continue
            if mode == "row":
                location = f"row {number}, column {source_names[c]}{suffix}"
            elif mode == "pointer":
                location = f"pointer {pointers[number - 1][c]}"
            else:
                location = f"line {row[log_index]}, field {source_names[c]}"
            provenance.append(
                loader.ProvenanceRow(
                    entity=entity_name,
                    entity_key=key,
                    field=cell_fields[c],
                    source_id=source_id,
                    location=location,
                    quote=cell,
                    confidence=1.0,
                )
            )
    return loader.RowBatch(entity=entity_name, columns=names, types=types, rows=rows, provenance=provenance)
