"""The `factpull build` verb: tables (and conversations) to a deployed, loaded, tested dmt project."""

import dataclasses
import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_USAGE = "usage: factpull build [--workspace DIR]"


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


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
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _err(text):
    print(text, file=sys.stderr)


def _rename(profile, new_name):
    if isinstance(profile, dict):
        return dict(profile, name=new_name)
    return dataclasses.replace(profile, name=new_name)


def _table_batch(rl, entity, profile, table, sheet, source_id):
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    key_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    col_fields = columns[offset:]
    loc_tail = [f", column {_get(c, 'source_name')}{suffix}" for c in _get(profile, "columns")]
    provenance_row = rl.ProvenanceRow
    rows = []
    prov = []
    for n, cells in enumerate(_get(table, "rows"), 1):
        row = [str(n)] + list(cells) if surrogate else list(cells)
        rows.append(row)
        key = "|".join(row[i] for i in key_idx)
        row_loc = f"row {n}"
        for j, cell in enumerate(cells):
            if cell is not None:
                prov.append(provenance_row(
                    entity=name, entity_key=key, field=col_fields[j], source_id=source_id,
                    location=row_loc + loc_tail[j], quote=cell, confidence=1.0))
    return rl.RowBatch(entity=name, columns=columns, types=types, rows=rows, provenance=prov)


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
             f"{_get(d, 'code')}: {_get(d, 'message')}")


def main(argv, *, repo_root="."):
    rest = list(argv[1:])
    if list(argv[:1]) != ["build"] or not (rest == [] or (len(rest) == 2 and rest[0] == "--workspace")):
        _err(f"factpull: {_USAGE}")
        return 3
    start = rest[1] if rest else os.getcwd()

    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    tabular_reader = _load("tabular-reader", repo_root)
    table_profiler = _load("table-profiler", repo_root)
    table_modeler = _load("table-modeler", repo_root)
    conversation_pipeline = _load("conversation-pipeline", repo_root)
    dmt_writer = _load("dmt-writer", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)
    record_loader = _load("record-loader", repo_root)

    try:
        # Step 1
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        # Step 2
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root)
        table_sources = []
        conv_sources = []
        skipped_kinds = 0
        for source in sources:
            if _get(source, "kind") == "table":
                table_sources.append(source)
            elif conversation_pipeline.is_conversation_source(source):
                conv_sources.append(source)
            else:
                skipped_kinds += 1
        if not table_sources and not conv_sources:
            _err("factpull: no table or conversation sources found")
            return 1
        # Step 3
        tables = []
        for source in sorted(table_sources, key=lambda s: _get(s, "source_id")):
            path = _get(source, "path")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular_reader.list_sheets(path):
                    tables.append((source, tabular_reader.read_table(path, sheet), sheet))
            else:
                tables.append((source, tabular_reader.read_table(path), None))
    except (fp_config.ConfigError, source_discovery.DiscoveryError, tabular_reader.TableReadError) as e:
        _err(f"factpull: {e}")
        return 3

    table_model = None
    table_items = []
    if table_sources:
        # Step 4
        profiles = []
        rows_by_table = {}
        seen = set()
        for source, table, sheet in tables:
            source_id = _get(source, "source_id")
            profile = table_profiler.profile_table(
                _get(table, "name"), source_id, _get(table, "columns"), _get(table, "rows"))
            pname = _get(profile, "name")
            if pname in seen:
                n = 2
                while f"{pname}_{n}" in seen:
                    n += 1
                pname = f"{pname}_{n}"
                profile = _rename(profile, pname)
            seen.add(pname)
            profiles.append(profile)
            rows_by_table[pname] = _get(table, "rows")
            table_items.append((profile, table, sheet, source_id))
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)
        # Step 5
        table_model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

    model = table_model
    conv = None
    if conv_sources:
        # Step 5a
        model_cfg = _get(config, "model")
        extract_cfg = _get(config, "extract")
        reserved = [_get(e, "name") for e in _get(table_model, "entity_types")] if table_model is not None else []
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
                repo_root=repo_root,
            )
        except Exception as e:
            if type(e).__name__ != "LlmError":
                raise
            _err(f"factpull: model call failed ({_get(e, 'category')}): {e}")
            return 1
        conv_model = _get(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = type(table_model)(
                entity_types=list(_get(table_model, "entity_types")) + list(_get(conv_model, "entity_types")),
                relationships=list(_get(table_model, "relationships")) + list(_get(conv_model, "relationships")),
            )

    print(f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
          f"skipped {skipped_kinds} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected != 0:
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
        for skipped in _get(conv, "skipped"):
            _err(f"factpull: skipped {skipped[0]}: {skipped[1]}")

    # Step 6
    output = _get(config, "output")
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    dmt_writer.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = _get(model, "entity_types")
    print(f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships -> {project_dir}")

    # Step 7
    dmt_command = os.environ[DMT_ENV] if DMT_ENV in os.environ else "dmt"
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    try:
        for cmd in ("compile", "plan", "apply"):
            result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _dmt_failed(cmd, result)
                return 1

        # Step 8
        schema = "main" if target == "duckdb" else "public"
        batches = []
        if table_model is not None:
            for (profile, table, sheet, source_id), entity in zip(table_items, _get(table_model, "entity_types")):
                batches.append(_table_batch(record_loader, entity, profile, table, sheet, source_id))
        if conv is not None:
            batches.extend(_get(conv, "batches"))
        try:
            counts = record_loader.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
        except record_loader.LoadError as e:
            _err(f"factpull: load failed: {e}")
            return 1
        for entity in entity_types:
            name = _get(entity, "name")
            print(f"Loaded {_get(counts, name)} rows into {name}")

        # Step 9
        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dmt_runner.DmtNotFound as e:
        _err(f"factpull: {e}")
        return 3
    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        _dmt_failed("test", result)
        return 1
    print("Build complete")

    # Step 10
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    return 0
