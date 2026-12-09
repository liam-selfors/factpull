"""The `factpull build` verb: tables (and conversations) to a loaded dmt project."""

import dataclasses
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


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
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        root = _tool_root()
        if root is not None:
            base = os.path.join(root, "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _err(text):
    print(text, file=sys.stderr, flush=True)


def _out(text):
    print(text, flush=True)


def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: "
            f"{_get(d, 'severity')} {_get(d, 'code')}: {_get(d, 'message')}"
        )


def _merge_models(first, second):
    entity_types = list(_get(first, "entity_types")) + list(_get(second, "entity_types"))
    relationships = list(_get(first, "relationships")) + list(_get(second, "relationships"))
    if isinstance(first, dict):
        return dict(first, entity_types=entity_types, relationships=relationships)
    return dataclasses.replace(first, entity_types=entity_types, relationships=relationships)


def _table_batch(record_loader, entity, item):
    table, source_id, sheet, profile = item
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    key_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
    sheet_suffix = f" of sheet {sheet}" if sheet is not None else ""
    rows = []
    provenance = []
    ProvenanceRow = record_loader.ProvenanceRow
    for n, cells in enumerate(_get(table, "rows"), start=1):
        row = ([str(n)] + list(cells)) if surrogate else list(cells)
        rows.append(row)
        entity_key = "|".join(row[i] for i in key_idx)
        for j, cell in enumerate(cells):
            if cell is None:
                continue
            provenance.append(
                ProvenanceRow(
                    entity=name,
                    entity_key=entity_key,
                    field=columns[j + offset],
                    source_id=source_id,
                    location=f"row {n}, column {source_names[j]}{sheet_suffix}",
                    quote=cell,
                    confidence=1.0,
                )
            )
    return record_loader.RowBatch(
        entity=name, columns=columns, types=types, rows=rows, provenance=provenance
    )


def _build(workspace_dir, repo_root, mods):
    fp_config = mods["fp_config"]
    source_discovery = mods["source_discovery"]
    conversation_pipeline = mods["conversation_pipeline"]
    tabular_reader = mods["tabular_reader"]
    table_profiler = mods["table_profiler"]
    table_modeler = mods["table_modeler"]
    dmt_writer = mods["dmt_writer"]
    dmt_runner = mods["dmt_runner"]
    record_loader = mods["record_loader"]

    # 1. Workspace
    workspace = fp_config.find_workspace(workspace_dir)
    config = fp_config.load_config(workspace)
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # 2. Sources
    sources = source_discovery.discover(
        _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
    )
    table_sources = []
    conv_sources = []
    other = 0
    for source in sources:
        if _get(source, "kind") == "table":
            table_sources.append(source)
        elif conversation_pipeline.is_conversation_source(source):
            conv_sources.append(source)
        else:
            other += 1
    if not table_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    table_items = {}
    table_count = 0
    model = None
    if table_sources:
        # 3. Tables
        read = []
        for source in sorted(table_sources, key=lambda s: _get(s, "source_id")):
            path = _get(source, "path")
            source_id = _get(source, "source_id")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular_reader.list_sheets(path):
                    read.append((tabular_reader.read_table(path, sheet), source_id, sheet))
            else:
                read.append((tabular_reader.read_table(path), source_id, None))
        table_count = len(read)

        # 4. Profiles
        profiles = []
        rows_by_table = {}
        seen = set()
        for table, source_id, sheet in read:
            profile = table_profiler.profile_table(
                _get(table, "name"), source_id, _get(table, "columns"), _get(table, "rows")
            )
            name = _get(profile, "name")
            if name in seen:
                k = 2
                while f"{name}_{k}" in seen:
                    k += 1
                name = f"{name}_{k}"
                _set(profile, "name", name)
            seen.add(name)
            profiles.append(profile)
            rows_by_table[name] = _get(table, "rows")
            table_items[name] = (table, source_id, sheet, profile)
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)

        # 5. Model
        model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

    # 5a. Conversations
    conv = None
    if conv_sources:
        llm_client = _load("llm-client", repo_root)
        reserved = [_get(e, "name") for e in _get(model, "entity_types")] if model is not None else []
        provider = _get(model_cfg, "provider")
        try:
            conv = conversation_pipeline.build_conversations(
                conv_sources,
                model=None if provider == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                repo_root=repo_root,
            )
        except llm_client.LlmError as e:
            _err(f"factpull: model call failed ({_get(e, 'category')}): {e}")
            return 1
        conv_model = _get(conv, "model")
        model = conv_model if model is None else _merge_models(model, conv_model)

    _out(
        f"Read {table_count} table(s) from {len(table_sources)} source(s); "
        f"skipped {other} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with "
            f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
            f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected"
        )
        if rejected != 0:
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{r} {n}" for r, n in reasons.items()) + ")"
        _out(line)
        for source_id, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # 6. Project
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = list(_get(model, "entity_types"))
    _out(
        f"Model: {len(entity_types)} entities, "
        f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
    )

    # 7. Deploy
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    for cmd in ("compile", "plan", "apply"):
        result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _report_dmt_failure(cmd, result)
            return 1

    # 8. Load
    schema = "main" if target == "duckdb" else "public"
    batches = []
    for entity in entity_types:
        item = table_items.get(_get(entity, "name"))
        if item is not None:
            batches.append(_table_batch(record_loader, entity, item))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    try:
        counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except record_loader.LoadError as e:
        _err(f"factpull: load failed: {e}")
        return 1
    for entity in entity_types:
        name = _get(entity, "name")
        _out(f"Loaded {_get(counts, name)} rows into {name}")

    # 9. Test
    result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    # 10. State
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    _out("Build complete")
    return 0


def main(argv, *, repo_root="."):
    args = list(argv)
    if not args or args[0] != "build":
        _err(f"factpull: unknown command: {' '.join(args)}")
        return 3
    rest = args[1:]
    workspace_dir = os.getcwd()
    if rest:
        if rest[0] != "--workspace" or len(rest) != 2:
            _err(f"factpull: bad argument: {' '.join(rest)}")
            return 3
        workspace_dir = rest[1]

    mods = {
        "fp_config": _load("fp-config", repo_root),
        "source_discovery": _load("source-discovery", repo_root),
        "conversation_pipeline": _load("conversation-pipeline", repo_root),
        "tabular_reader": _load("tabular-reader", repo_root),
        "table_profiler": _load("table-profiler", repo_root),
        "table_modeler": _load("table-modeler", repo_root),
        "dmt_writer": _load("dmt-writer", repo_root),
        "dmt_runner": _load("dmt-runner", repo_root),
        "record_loader": _load("record-loader", repo_root),
    }
    errors = (
        mods["fp_config"].ConfigError,
        mods["source_discovery"].DiscoveryError,
        mods["tabular_reader"].TableReadError,
        mods["dmt_runner"].DmtNotFound,
    )
    try:
        return _build(workspace_dir, repo_root, mods)
    except errors as e:
        _err(f"factpull: {e}")
        return 3
