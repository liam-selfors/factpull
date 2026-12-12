"""The `factpull build` verb: tables and conversations to a loaded, tested dmt project."""

import dataclasses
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


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _combine(a, b):
    entity_types = list(_get(a, "entity_types")) + list(_get(b, "entity_types"))
    relationships = list(_get(a, "relationships")) + list(_get(b, "relationships"))
    if isinstance(a, dict):
        return {**a, "entity_types": entity_types, "relationships": relationships}
    return dataclasses.replace(a, entity_types=entity_types, relationships=relationships)


def _set_name(profile, name):
    if isinstance(profile, dict):
        profile["name"] = name
    else:
        setattr(profile, "name", name)


def _table_batches(record_loader, table_model, items):
    batches = []
    for entity, (source, table, sheet, profile) in zip(_get(table_model, "entity_types"), items):
        name = _get(entity, "name")
        fields = list(_get(entity, "fields"))
        columns = [_get(f, "name") for f in fields]
        types = [_get(f, "type") for f in fields]
        pk_index = [columns.index(k) for k in _get(entity, "primary_key")]
        surrogate = not _get(profile, "primary_key")
        col_fields = columns[1:] if surrogate else columns
        source_names = [_get(c, "source_name") for c in _get(profile, "columns")]
        source_id = _get(source, "source_id")
        suffix = f" of sheet {sheet}" if sheet is not None else ""
        rows = []
        provenance = []
        for n, row in enumerate(_get(table, "rows"), 1):
            cells = ([str(n)] if surrogate else []) + list(row)
            rows.append(cells)
            key = "|".join(cells[i] for i in pk_index)
            for j, cell in enumerate(row):
                if cell is not None:
                    provenance.append(record_loader.ProvenanceRow(
                        entity=name, entity_key=key, field=col_fields[j], source_id=source_id,
                        location=f"row {n}, column {source_names[j]}{suffix}",
                        quote=cell, confidence=1.0))
        batches.append(record_loader.RowBatch(
            entity=name, columns=columns, types=types, rows=rows, provenance=provenance))
    return batches


def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
             f"{_get(d, 'code')}: {_get(d, 'message')}")


def main(argv, *, repo_root="."):
    rest = list(argv[1:])
    if argv[:1] == ["build"] and rest == []:
        start = os.getcwd()
    elif argv[:1] == ["build"] and len(rest) == 2 and rest[0] == "--workspace":
        start = rest[1]
    else:
        _err("factpull: bad arguments: " + " ".join(argv))
        return 3

    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    tabular_reader = _load("tabular-reader", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)

    try:
        return _run(start, repo_root, fp_config, source_discovery, tabular_reader, dmt_runner)
    except (fp_config.ConfigError, source_discovery.DiscoveryError,
            tabular_reader.TableReadError, dmt_runner.DmtNotFound) as e:
        _err(f"factpull: {e}")
        return 3
    except Exception as e:
        if type(e).__name__ != "LlmError":
            raise
        message = e.message if hasattr(e, "message") else str(e)
        _err(f"factpull: model call failed ({_get(e, 'category')}): {message}")
        return 1


def _run(start, repo_root, fp_config, source_discovery, tabular_reader, dmt_runner):
    conversation_pipeline = _load("conversation-pipeline", repo_root)
    table_profiler = _load("table-profiler", repo_root)
    table_modeler = _load("table-modeler", repo_root)
    dmt_writer = _load("dmt-writer", repo_root)
    record_loader = _load("record-loader", repo_root)

    # Step 1
    workspace = fp_config.find_workspace(start)
    config = fp_config.load_config(workspace)
    cfg_sources = _get(config, "sources")
    cfg_model = _get(config, "model")
    cfg_extract = _get(config, "extract")
    cfg_output = _get(config, "output")

    # Step 2
    sources = source_discovery.discover(
        _get(cfg_sources, "paths"), _get(cfg_sources, "exclude"), workspace, repo_root=repo_root)
    table_sources = []
    conv_sources = []
    skipped = 0
    for s in sources:
        if _get(s, "kind") == "table":
            table_sources.append(s)
        elif conversation_pipeline.is_conversation_source(s):
            conv_sources.append(s)
        else:
            skipped += 1
    if not table_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    table_model = None
    items = []
    if table_sources:
        # Step 3
        for s in sorted(table_sources, key=lambda x: _get(x, "source_id")):
            path = _get(s, "path")
            if path.lower().endswith(".xlsx"):
                for sheet in tabular_reader.list_sheets(path):
                    items.append([s, tabular_reader.read_table(path, sheet), sheet])
            else:
                items.append([s, tabular_reader.read_table(path), None])
        # Step 4
        used = set()
        profiles = []
        rows_by_table = {}
        for item in items:
            s, table, _sheet = item
            profile = table_profiler.profile_table(
                _get(table, "name"), _get(s, "source_id"), _get(table, "columns"), _get(table, "rows"))
            base = _get(profile, "name")
            name = base
            k = 2
            while name in used:
                name = f"{base}_{k}"
                k += 1
            if name != base:
                _set_name(profile, name)
            used.add(name)
            profiles.append(profile)
            rows_by_table[name] = _get(table, "rows")
            item.append(profile)
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)
        # Step 5
        table_model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

    # Step 5a
    conv = None
    model = table_model
    if conv_sources:
        reserved = [] if table_model is None else [
            _get(e, "name") for e in _get(table_model, "entity_types")]
        llm_model = None if _get(cfg_model, "provider") == "none" else _get(cfg_model, "extract_model")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conv = conversation_pipeline.build_conversations(
            conv_sources,
            model=llm_model,
            cache_dir=os.path.join(workspace, ".factpull", "llm"),
            max_chars=_get(cfg_extract, "chunk_chars"),
            min_confidence=_get(cfg_extract, "min_confidence"),
            reserved=reserved,
            passes=_get(cfg_extract, "passes"),
            ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
            now=now,
            repo_root=repo_root,
        )
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)

    _out(f"Read {len(items)} table(s) from {len(table_sources)} source(s); "
         f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected != 0:
            line += " (" + ", ".join(
                f"{r} {n}" for r, n in _get(conv, "rejected_by_reason").items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        line = f"Discrepancies: {opened} open"
        if opened != 0:
            line += " (" + ", ".join(
                f"{k} {n}" for k, n in _get(ledger, "open_by_kind").items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        _out(line)
        for source_id, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # Step 6
    project_dir = _get(cfg_output, "project_dir")
    target = _get(cfg_output, "target")
    duckdb_path = _get(cfg_output, "duckdb_path")
    postgres_url = _get(cfg_output, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    _out(f"Model: {len(_get(model, 'entity_types'))} entities, "
         f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # Step 7
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _get(result, "ok"):
            _report_dmt_failure(args[0], result)
            return 1

    # Step 8
    batches = []
    if table_model is not None:
        batches.extend(_table_batches(record_loader, table_model, items))
    if conv is not None:
        batches.extend(_get(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except record_loader.LoadError as e:
        _err(f"factpull: load failed: {e}")
        return 1
    for entity in _get(model, "entity_types"):
        name = _get(entity, "name")
        _out(f"Loaded {counts.get(name, 0)} rows into {name}")

    # Step 9
    result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_get(result, "stdout"))
    sys.stdout.flush()
    if not _get(result, "ok"):
        _out("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    # Step 10
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    _out("Build complete")
    return 0
