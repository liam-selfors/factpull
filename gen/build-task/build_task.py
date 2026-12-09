"""The `factpull build` verb: tables (and conversations) to a deployed, loaded dmt project."""

import dataclasses
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"


def _g(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, module_name, repo_root):
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, module_name + ".py"))
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _err(text):
    print(text, file=sys.stderr, flush=True)


def _out(text):
    print(text, flush=True)


def _is_llm_error(exc):
    return any(cls.__name__ == "LlmError" for cls in type(exc).__mro__)


def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_g(result, 'exit_code')})")
    for d in _g(result, "diagnostics"):
        _err(f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} {_g(d, 'code')}: {_g(d, 'message')}")


def _batch(record_loader, entity, profile, table, source_id, sheet):
    fields = _g(entity, "fields")
    field_names = [_g(f, "name") for f in fields]
    types = [_g(f, "type") for f in fields]
    entity_name = _g(entity, "name")
    surrogate = len(_g(profile, "primary_key")) == 0
    offset = 1 if surrogate else 0
    pk_idx = [field_names.index(k) for k in _g(entity, "primary_key")]
    col_profiles = _g(profile, "columns")
    col_fields = [field_names[j + offset] for j in range(len(col_profiles))]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    col_locs = [f", column {_g(c, 'source_name')}{suffix}" for c in col_profiles]
    ProvenanceRow = record_loader.ProvenanceRow
    rows = []
    prov = []
    for n, row in enumerate(_g(table, "rows"), start=1):
        full = ([str(n)] if surrogate else []) + list(row)
        rows.append(full)
        key = "|".join(full[i] for i in pk_idx)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            prov.append(ProvenanceRow(
                entity=entity_name, entity_key=key, field=col_fields[j],
                source_id=source_id, location=f"row {n}{col_locs[j]}",
                quote=cell, confidence=1.0))
    return record_loader.RowBatch(entity=entity_name, columns=field_names, types=types,
                                  rows=rows, provenance=prov)


def main(argv, *, repo_root="."):
    fp_config = _load("fp-config", "fp_config", repo_root)
    source_discovery = _load("source-discovery", "source_discovery", repo_root)
    tabular_reader = _load("tabular-reader", "tabular_reader", repo_root)
    table_profiler = _load("table-profiler", "table_profiler", repo_root)
    table_modeler = _load("table-modeler", "table_modeler", repo_root)
    conversation_pipeline = _load("conversation-pipeline", "conversation_pipeline", repo_root)
    dmt_writer = _load("dmt-writer", "dmt_writer", repo_root)
    dmt_runner = _load("dmt-runner", "dmt_runner", repo_root)
    record_loader = _load("record-loader", "record_loader", repo_root)

    argv = list(argv)
    rest = argv[1:]
    if argv[:1] != ["build"] or not (rest == [] or (len(rest) == 2 and rest[0] == "--workspace")):
        _err(f"factpull: bad arguments: {' '.join(argv)}; usage: factpull build [--workspace DIR]")
        return 3
    start = rest[1] if rest else os.getcwd()

    try:
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        workspace = _g(config, "workspace")
        sources_cfg = _g(config, "sources")
        sources = source_discovery.discover(_g(sources_cfg, "paths"), _g(sources_cfg, "exclude"),
                                            workspace, repo_root=repo_root)
        table_sources = []
        conv_sources = []
        other = 0
        for s in sources:
            if _g(s, "kind") == "table":
                table_sources.append(s)
            elif conversation_pipeline.is_conversation_source(s):
                conv_sources.append(s)
            else:
                other += 1
        if not table_sources and not conv_sources:
            _err("factpull: no table or conversation sources found")
            return 1

        table_sources.sort(key=lambda s: _g(s, "source_id"))
        tables = []  # (source_id, table, sheet)
        for s in table_sources:
            path = _g(s, "path")
            sid = _g(s, "source_id")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular_reader.list_sheets(path):
                    tables.append((sid, tabular_reader.read_table(path, sheet), sheet))
            else:
                tables.append((sid, tabular_reader.read_table(path), None))
    except (fp_config.ConfigError, source_discovery.DiscoveryError,
            tabular_reader.TableReadError) as e:
        _err(f"factpull: {e}")
        return 3

    model = None
    table_entity_names = []
    batches = []
    if table_sources:
        profiles = []
        seen = set()
        rows_by_table = {}
        for sid, table, _sheet in tables:
            p = table_profiler.profile_table(_g(table, "name"), sid, _g(table, "columns"), _g(table, "rows"))
            name = _g(p, "name")
            if name in seen:
                k = 2
                while f"{name}_{k}" in seen:
                    k += 1
                name = f"{name}_{k}"
                p = dataclasses.replace(p, name=name)
            seen.add(name)
            profiles.append(p)
            rows_by_table[name] = _g(table, "rows")
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)
        model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
        entities = {_g(e, "name"): e for e in _g(model, "entity_types")}
        table_entity_names = [_g(e, "name") for e in _g(model, "entity_types")]
        for p, (sid, table, sheet) in zip(profiles, tables):
            batches.append(_batch(record_loader, entities[_g(p, "name")], p, table, sid, sheet))

    conv = None
    if conv_sources:
        model_cfg = _g(config, "model")
        extract_cfg = _g(config, "extract")
        llm_model = None if _g(model_cfg, "provider") == "none" else _g(model_cfg, "extract_model")
        try:
            conv = conversation_pipeline.build_conversations(
                conv_sources, model=llm_model,
                cache_dir=os.path.join(workspace, ".factpull", "llm"),
                max_chars=_g(extract_cfg, "chunk_chars"),
                min_confidence=_g(extract_cfg, "min_confidence"),
                reserved=list(table_entity_names), repo_root=repo_root)
        except Exception as e:
            if _is_llm_error(e):
                _err(f"factpull: model call failed ({getattr(e, 'category')}): {e}")
                return 1
            raise
        conv_model = _g(conv, "model")
        if model is None:
            model = conv_model
        else:
            model = type(model)(
                entity_types=list(_g(model, "entity_types")) + list(_g(conv_model, "entity_types")),
                relationships=list(_g(model, "relationships")) + list(_g(conv_model, "relationships")))
        batches.extend(_g(conv, "batches"))

    _out(f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
         f"skipped {other} source(s) of other kinds")
    if conv is not None:
        _out(f"Read {_g(conv, 'conversations')} conversation(s) with {_g(conv, 'messages')} message(s) "
             f"from {_g(conv, 'sources')} source(s); {_g(conv, 'facts')} fact(s) kept, "
             f"{_g(conv, 'rejected')} rejected")
        for sid, message in _g(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {message}")

    out = _g(config, "output")
    project_dir = _g(out, "project_dir")
    target = _g(out, "target")
    duckdb_path = _g(out, "duckdb_path")
    postgres_url = _g(out, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    _out(f"Model: {len(_g(model, 'entity_types'))} entities, "
         f"{len(_g(model, 'relationships'))} relationships -> {project_dir}")

    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    try:
        for cmd in ("compile", "plan", "apply"):
            result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
            if not _g(result, "ok"):
                _report_dmt_failure(cmd, result)
                return 1

        schema = "main" if target == "duckdb" else "public"
        try:
            counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches,
                                        repo_root=repo_root)
        except record_loader.LoadError as e:
            _err(f"factpull: load failed: {e}")
            return 1
        for e in _g(model, "entity_types"):
            name = _g(e, "name")
            _out(f"Loaded {counts[name]} rows into {name}")

        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dmt_runner.DmtNotFound as e:
        _err(f"factpull: {e}")
        return 3

    sys.stdout.write(_g(result, "stdout"))
    sys.stdout.flush()
    if not _g(result, "ok"):
        _out("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1
    _out("Build complete")
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
