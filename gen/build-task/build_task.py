"""The `factpull build` verb: tables and conversations to a loaded dmt project."""

import datetime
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


def _load(slug, module_name, repo_root):
    base = os.path.join(repo_root, "gen", slug)
    root = _tool_root()
    if not os.path.isdir(base) and root is not None:
        base = os.path.join(root, "gen", slug)
    path = os.path.join(base, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _is_llm_error(error):
    return any(cls.__name__ == "LlmError" for cls in type(error).__mro__)


def _combine(base, entity_types, relationships):
    if isinstance(base, dict):
        return {**base, "entity_types": entity_types, "relationships": relationships}
    import dataclasses
    return dataclasses.replace(base, entity_types=entity_types, relationships=relationships)


def _err(text):
    print(text, file=sys.stderr, flush=True)


def _out(text):
    print(text, flush=True)


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
             f"{_get(d, 'code')}: {_get(d, 'message')}")


def _table_batch(record_loader, entity, profile, table, source_id, sheet):
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    field_names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    pk = list(_get(entity, "primary_key"))
    surrogate = not _get(profile, "primary_key")
    col_profiles = _get(profile, "columns")
    col_names = [_get(c, "name") for c in col_profiles]
    source_names = [_get(c, "source_name") for c in col_profiles]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    rows = []
    provenance = []
    for n, row in enumerate(_get(table, "rows"), start=1):
        cells = list(row)
        full = ([str(n)] + cells) if surrogate else cells
        rows.append(full)
        values = dict(zip(field_names, full))
        key = "|".join(values[k] for k in pk)
        for i, cell in enumerate(cells):
            if cell is None:
                continue
            provenance.append(record_loader.ProvenanceRow(
                entity=name,
                entity_key=key,
                field=col_names[i],
                source_id=source_id,
                location=f"row {n}, column {source_names[i]}{suffix}",
                quote=cell,
                confidence=1.0,
            ))
    return record_loader.RowBatch(entity=name, columns=field_names, types=types,
                                  rows=rows, provenance=provenance)


def main(argv, *, repo_root="."):
    args = list(argv)
    workspace_arg = None
    if not args or args[0] != "build":
        _err("factpull: usage: factpull build [--workspace DIR]")
        return 3
    rest = args[1:]
    if rest:
        if len(rest) == 2 and rest[0] == "--workspace":
            workspace_arg = rest[1]
        else:
            _err(f"factpull: bad argument: {' '.join(rest)}")
            return 3

    fp_config = _load("fp-config", "fp_config", repo_root)
    source_discovery = _load("source-discovery", "source_discovery", repo_root)
    conversation_pipeline = _load("conversation-pipeline", "conversation_pipeline", repo_root)
    tabular_reader = _load("tabular-reader", "tabular_reader", repo_root)
    table_profiler = _load("table-profiler", "table_profiler", repo_root)
    table_modeler = _load("table-modeler", "table_modeler", repo_root)
    dmt_writer = _load("dmt-writer", "dmt_writer", repo_root)
    dmt_runner = _load("dmt-runner", "dmt_runner", repo_root)
    record_loader = _load("record-loader", "record_loader", repo_root)

    usage_errors = (fp_config.ConfigError, source_discovery.DiscoveryError,
                    tabular_reader.TableReadError, dmt_runner.DmtNotFound,
                    dmt_writer.WriteError)
    try:
        return _build(workspace_arg, repo_root, fp_config, source_discovery,
                      conversation_pipeline, tabular_reader, table_profiler,
                      table_modeler, dmt_writer, dmt_runner, record_loader)
    except usage_errors as e:
        _err(f"factpull: {e}")
        return 3


def _build(workspace_arg, repo_root, fp_config, source_discovery, conversation_pipeline,
           tabular_reader, table_profiler, table_modeler, dmt_writer, dmt_runner,
           record_loader):
    # 1. Workspace
    workspace = fp_config.find_workspace(workspace_arg or os.getcwd())
    config = fp_config.load_config(workspace)
    sources_cfg = _get(config, "sources")
    output = _get(config, "output")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")

    # 2. Sources
    sources = source_discovery.discover(_get(sources_cfg, "paths"), _get(sources_cfg, "exclude"),
                                        workspace, repo_root=repo_root)
    table_sources = []
    conv_sources = []
    for s in sources:
        if _get(s, "kind") == "table":
            table_sources.append(s)
        elif conversation_pipeline.is_conversation_source(s):
            conv_sources.append(s)
    skipped_count = len(sources) - len(table_sources) - len(conv_sources)
    if not table_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    entries = []
    table_model = None
    model = None
    table_entities = []
    table_rels = []
    if table_sources:
        # 3. Tables
        for s in sorted(table_sources, key=lambda x: _get(x, "source_id")):
            path = _get(s, "path")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular_reader.list_sheets(path):
                    entries.append([s, tabular_reader.read_table(path, sheet), sheet, None])
            else:
                entries.append([s, tabular_reader.read_table(path), None, None])
        # 4. Profiles
        used = set()
        profiles = []
        rows_by_table = {}
        for entry in entries:
            s, table = entry[0], entry[1]
            profile = table_profiler.profile_table(_get(table, "name"), _get(s, "source_id"),
                                                   _get(table, "columns"), _get(table, "rows"))
            name = _get(profile, "name")
            if name in used:
                n = 2
                while f"{name}_{n}" in used:
                    n += 1
                name = f"{name}_{n}"
                _set(profile, "name", name)
            used.add(name)
            entry[3] = profile
            profiles.append(profile)
            rows_by_table[name] = _get(table, "rows")
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)
        # 5. Model
        table_model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
        table_entities = list(_get(table_model, "entity_types"))
        table_rels = list(_get(table_model, "relationships"))
        model = table_model

    conv = None
    if conv_sources:
        # 5a. Conversations
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        extract_model = (None if _get(model_cfg, "provider") == "none"
                         else _get(model_cfg, "extract_model"))
        try:
            conv = conversation_pipeline.build_conversations(
                conv_sources,
                model=extract_model,
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=[_get(e, "name") for e in table_entities],
                passes=_get(extract_cfg, "passes"),
                ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                now=now,
                repo_root=repo_root,
            )
        except Exception as e:
            if _is_llm_error(e):
                _err(f"factpull: model call failed ({getattr(e, 'category', None)}): {e}")
                return 1
            raise
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = _combine(table_model,
                             table_entities + list(_get(conv_model, "entity_types")),
                             table_rels + list(_get(conv_model, "relationships")))

    _out(f"Read {len(entries)} table(s) from {len(table_sources)} source(s); "
         f"skipped {skipped_count} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected:
            by_reason = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_reason.items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count:
            by_kind = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_kind.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        _out(line)
        for item in _get(conv, "skipped"):
            _err(f"factpull: skipped {item[0]}: {item[1]}")

    # 6. Project
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url,
                             repo_root=repo_root)
    entity_types = list(_get(model, "entity_types"))
    _out(f"Model: {len(entity_types)} entities, "
         f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # 7. Deploy
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    for cmd in ("compile", "plan", "apply"):
        result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _dmt_failed(cmd, result)
            return 1

    # 8. Load
    schema = "main" if target == "duckdb" else "public"
    entity_by_name = {_get(e, "name"): e for e in table_entities}
    batches = []
    for s, table, sheet, profile in entries:
        entity = entity_by_name[_get(profile, "name")]
        batches.append(_table_batch(record_loader, entity, profile, table,
                                    _get(s, "source_id"), sheet))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    try:
        counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches,
                                    repo_root=repo_root)
    except record_loader.LoadError as e:
        _err(f"factpull: load failed: {e}")
        return 1
    for e in entity_types:
        name = _get(e, "name")
        _out(f"Loaded {counts.get(name, 0)} rows into {name}")

    # 9. Test
    result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _dmt_failed("test", result)
        return 1
    _out("Build complete")

    # 10. State
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
