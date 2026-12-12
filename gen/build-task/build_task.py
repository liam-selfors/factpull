"""The `factpull build` verb: tables and conversations to a loaded, tested dmt project."""

import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"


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
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _err(text):
    print(text, file=sys.stderr)


def _is_llm_error(error):
    return any(c.__name__ == "LlmError" for c in type(error).__mro__)


def _combine(table_model, conv_model):
    entity_types = list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types"))
    relationships = list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships"))
    if isinstance(table_model, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return type(table_model)(entity_types=entity_types, relationships=relationships)


def _dmt_failed(result):
    _err(f"factpull: dmt {_get(result, 'args')[0]} failed (exit {_get(result, 'exit_code')})")
    for diag in _get(result, "diagnostics"):
        _err(
            f"  {_get(diag, 'path')}:{_get(diag, 'line')}: "
            f"{_get(diag, 'severity')} {_get(diag, 'code')}: {_get(diag, 'message')}"
        )


def _table_batch(record_loader, entity, profile, source_id, table, sheet):
    fields = _get(entity, "fields")
    names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    entity_name = _get(entity, "name")
    surrogate = len(_get(profile, "primary_key")) == 0
    offset = 1 if surrogate else 0
    pk_idx = [names.index(k) for k in _get(entity, "primary_key")]
    source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    ProvenanceRow = record_loader.ProvenanceRow
    rows = []
    provenance = []
    for n, row in enumerate(_get(table, "rows"), 1):
        full = [str(n)] + list(row) if surrogate else list(row)
        rows.append(full)
        key = "|".join(full[i] for i in pk_idx)
        for i, cell in enumerate(row):
            if cell is None:
                continue
            provenance.append(ProvenanceRow(
                entity=entity_name,
                entity_key=key,
                field=names[i + offset],
                source_id=source_id,
                location=f"row {n}, column {source_names[i]}{suffix}",
                quote=cell,
                confidence=1.0,
            ))
    return record_loader.RowBatch(
        entity=entity_name, columns=names, types=types, rows=rows, provenance=provenance
    )


def main(argv, *, repo_root="."):
    args = list(argv[1:])
    if args and not (len(args) == 2 and args[0] == "--workspace"):
        _err(f"factpull: unexpected arguments: {' '.join(args)}")
        return 3
    start = args[1] if args else os.getcwd()
    dmt_command = os.environ.get(DMT_ENV, "dmt")

    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    conversation_pipeline = _load("conversation-pipeline", repo_root)

    # 1. Workspace
    try:
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as e:
        _err(f"factpull: {e}")
        return 3
    workspace = _get(config, "workspace")
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output_cfg = _get(config, "output")

    # 2. Sources
    try:
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
        )
    except source_discovery.DiscoveryError as e:
        _err(f"factpull: {e}")
        return 3
    table_sources = []
    conv_sources = []
    skipped = 0
    for source in sources:
        if _get(source, "kind") == "table":
            table_sources.append(source)
        elif conversation_pipeline.is_conversation_source(source):
            conv_sources.append(source)
        else:
            skipped += 1
    if not table_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    record_loader = _load("record-loader", repo_root)

    table_model = None
    table_batches = []
    entries = []
    profiles = []
    if table_sources:
        tabular_reader = _load("tabular-reader", repo_root)
        table_profiler = _load("table-profiler", repo_root)
        table_modeler = _load("table-modeler", repo_root)

        # 3. Tables
        try:
            for source in sorted(table_sources, key=lambda s: _get(s, "source_id")):
                path = _get(source, "path")
                if os.path.splitext(path)[1].lower() == ".xlsx":
                    for sheet in tabular_reader.list_sheets(path):
                        entries.append((source, tabular_reader.read_table(path, sheet), sheet))
                else:
                    entries.append((source, tabular_reader.read_table(path), None))
        except tabular_reader.TableReadError as e:
            _err(f"factpull: {e}")
            return 3

        # 4. Profiles
        seen = set()
        rows_by_table = {}
        for source, table, _sheet in entries:
            profile = table_profiler.profile_table(
                _get(table, "name"), _get(source, "source_id"),
                _get(table, "columns"), _get(table, "rows"),
            )
            name = _get(profile, "name")
            if name in seen:
                n = 2
                while f"{name}_{n}" in seen:
                    n += 1
                name = f"{name}_{n}"
                _set(profile, "name", name)
            seen.add(name)
            profiles.append(profile)
            rows_by_table[name] = _get(table, "rows")
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)

        # 5. Model
        table_model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
        entities = {_get(et, "name"): et for et in _get(table_model, "entity_types")}
        for (source, table, sheet), profile in zip(entries, profiles):
            table_batches.append(_table_batch(
                record_loader, entities[_get(profile, "name")], profile,
                _get(source, "source_id"), table, sheet,
            ))

    model = table_model
    batches = list(table_batches)
    conv = None
    # 5a. Conversations
    if conv_sources:
        reserved = (
            [_get(et, "name") for et in _get(table_model, "entity_types")] if table_model is not None else []
        )
        tables = [
            {"source_id": _get(source, "source_id"), "entity": _get(profile, "name"),
             "columns": _get(table, "columns"), "rows": _get(table, "rows")}
            for (source, table, _sheet), profile in zip(entries, profiles)
        ]
        provider = _get(model_cfg, "provider")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = conversation_pipeline.build_conversations(
                conv_sources,
                model=None if provider == "none" else _get(model_cfg, "extract_model"),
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
        except Exception as e:
            if not _is_llm_error(e):
                raise
            _err(f"factpull: model call failed ({e.category}): {e}")
            return 1
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)
        batches.extend(_get(conv, "batches"))

    print(
        f"Read {len(entries)} table(s) from {len(table_sources)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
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
        print(line)
        ledger = _get(conv, "ledger")
        line = f"Discrepancies: {_get(ledger, 'open')} open"
        if _get(ledger, "open") != 0:
            kinds = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for item in _get(conv, "skipped"):
            _err(f"factpull: skipped {item[0]}: {item[1]}")

    # 6. Project
    dmt_writer = _load("dmt-writer", repo_root)
    project_dir = _get(output_cfg, "project_dir")
    target = _get(output_cfg, "target")
    duckdb_path = _get(output_cfg, "duckdb_path")
    postgres_url = _get(output_cfg, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = _get(model, "entity_types")
    print(
        f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships "
        f"-> {project_dir}"
    )

    # 7. Deploy
    dmt_runner = _load("dmt-runner", repo_root)
    password = urllib.parse.urlsplit(postgres_url).password or ""
    env = {"FACTPULL_PG_PASSWORD": password}
    try:
        for dmt_args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dmt_runner.run_dmt(project_dir, dmt_args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _dmt_failed(result)
                return 1

        # 8. Load
        schema = "main" if target == "duckdb" else "public"
        try:
            counts = record_loader.load(
                target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root
            )
        except record_loader.LoadError as e:
            _err(f"factpull: load failed: {e}")
            return 1
        for et in entity_types:
            name = _get(et, "name")
            print(f"Loaded {counts.get(name, 0)} rows into {name}")

        # 9. Test
        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dmt_runner.DmtNotFound as e:
        _err(f"factpull: {e}")
        return 3
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        _dmt_failed(result)
        return 1
    print("Build complete")

    # 10. State
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
