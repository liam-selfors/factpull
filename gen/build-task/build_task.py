"""The `factpull build` verb: sources -> model -> dmt project -> rows."""

import datetime
import importlib.util
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"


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
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    path = os.path.join(directory, name + ".py")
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
    return any(cls.__name__ == "LlmError" for cls in type(exc).__mro__)


def _table_batch(record_loader, entity, profile, table, source_id, sheet):
    entity_name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    profile_columns = _get(profile, "columns")
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    key_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    suffix = "" if sheet is None else f" of sheet {sheet}"
    cols = [
        (j, columns[j + offset], f", column {_get(pc, 'source_name')}{suffix}")
        for j, pc in enumerate(profile_columns)
    ]
    provenance_row = record_loader.ProvenanceRow
    rows = []
    provenance = []
    for n, cells in enumerate(_get(table, "rows"), start=1):
        row = [str(n)] + list(cells) if surrogate else list(cells)
        rows.append(row)
        entity_key = "|".join(row[i] for i in key_idx)
        for j, field_name, tail in cols:
            cell = cells[j]
            if cell is not None:
                provenance.append(
                    provenance_row(
                        entity=entity_name,
                        entity_key=entity_key,
                        field=field_name,
                        source_id=source_id,
                        location=f"row {n}{tail}",
                        quote=cell,
                        confidence=1.0,
                    )
                )
    return record_loader.RowBatch(
        entity=entity_name,
        columns=columns,
        types=types,
        rows=rows,
        provenance=provenance,
    )


def _dmt_failed(result):
    cmd = _get(result, "args")[0]
    print(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})", file=sys.stderr)
    for d in _get(result, "diagnostics"):
        print(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
            f"{_get(d, 'code')}: {_get(d, 'message')}",
            file=sys.stderr,
        )


def main(argv, *, repo_root="."):
    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    conversation_pipeline = _load("conversation-pipeline", repo_root)
    tabular_reader = _load("tabular-reader", repo_root)
    table_profiler = _load("table-profiler", repo_root)
    table_modeler = _load("table-modeler", repo_root)
    dmt_writer = _load("dmt-writer", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)
    record_loader = _load("record-loader", repo_root)

    rest = list(argv[1:])
    if list(argv[:1]) != ["build"]:
        print("factpull: expected the build verb", file=sys.stderr)
        return 3
    if not rest:
        start = os.getcwd()
    elif len(rest) == 2 and rest[0] == "--workspace":
        start = rest[1]
    else:
        print(f"factpull: bad arguments: {' '.join(rest)}", file=sys.stderr)
        return 3

    try:
        # 1. Workspace
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        output_cfg = _get(config, "output")
        project_dir = _get(output_cfg, "project_dir")
        target = _get(output_cfg, "target")
        duckdb_path = _get(output_cfg, "duckdb_path")
        postgres_url = _get(output_cfg, "postgres_url")

        # 2. Sources
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"),
            _get(sources_cfg, "exclude"),
            workspace,
            repo_root=repo_root,
        )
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
            print("factpull: no table or conversation sources found", file=sys.stderr)
            return 1

        tables = []  # (source_id, sheet, table, profile)
        table_entities = []
        model = None
        if table_sources:
            # 3. Tables
            read = []
            for source in sorted(table_sources, key=lambda s: _get(s, "source_id")):
                path = _get(source, "path")
                source_id = _get(source, "source_id")
                if path.lower().endswith(".xlsx"):
                    for sheet in tabular_reader.list_sheets(path):
                        read.append((source_id, sheet, tabular_reader.read_table(path, sheet)))
                else:
                    read.append((source_id, None, tabular_reader.read_table(path)))

            # 4. Profiles
            profiles = []
            rows_by_table = {}
            seen = set()
            for source_id, sheet, table in read:
                profile = table_profiler.profile_table(
                    _get(table, "name"),
                    source_id,
                    _get(table, "columns"),
                    _get(table, "rows"),
                )
                base = _get(profile, "name")
                name = base
                n = 2
                while name in seen:
                    name = f"{base}_{n}"
                    n += 1
                if name != base:
                    _set(profile, "name", name)
                seen.add(name)
                profiles.append(profile)
                rows_by_table[name] = _get(table, "rows")
                tables.append((source_id, sheet, table, profile))
            inclusions = table_profiler.find_relationships(profiles, rows_by_table)

            # 5. Model
            model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
            table_entities = list(_get(model, "entity_types"))

        # 5a. Conversations
        conv = None
        if conv_sources:
            model_cfg = _get(config, "model")
            extract_cfg = _get(config, "extract")
            try:
                conv = conversation_pipeline.build_conversations(
                    conv_sources,
                    model=(
                        None
                        if _get(model_cfg, "provider") == "none"
                        else _get(model_cfg, "extract_model")
                    ),
                    cache_dir=os.path.join(workspace, ".factpull", "llm"),
                    max_chars=_get(extract_cfg, "chunk_chars"),
                    min_confidence=_get(extract_cfg, "min_confidence"),
                    reserved=[_get(e, "name") for e in table_entities],
                    passes=_get(extract_cfg, "passes"),
                    ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
                    now=datetime.datetime.now(datetime.timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    tables=[
                        {
                            "source_id": source_id,
                            "entity": _get(profile, "name"),
                            "columns": _get(table, "columns"),
                            "rows": _get(table, "rows"),
                        }
                        for source_id, sheet, table, profile in tables
                    ],
                    repo_root=repo_root,
                )
            except Exception as exc:
                if not _is_llm_error(exc):
                    raise
                print(
                    f"factpull: model call failed ({getattr(exc, 'category', '')}): "
                    f"{getattr(exc, 'message', str(exc))}",
                    file=sys.stderr,
                )
                return 1
            conv_model = _get(conv, "model")
            if model is None:
                model = conv_model
            else:
                model = type(model)(
                    entity_types=list(_get(model, "entity_types"))
                    + list(_get(conv_model, "entity_types")),
                    relationships=list(_get(model, "relationships"))
                    + list(_get(conv_model, "relationships")),
                )

        print(
            f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
            f"skipped {skipped} source(s) of other kinds"
        )
        if conv is not None:
            rejected = _get(conv, "rejected")
            line = (
                f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected"
            )
            if rejected != 0:
                by_reason = _get(conv, "rejected_by_reason")
                line += " (" + ", ".join(f"{k} {v}" for k, v in by_reason.items()) + ")"
            print(line)
            ledger = _get(conv, "ledger")
            open_count = _get(ledger, "open")
            line = f"Discrepancies: {open_count} open"
            if open_count != 0:
                by_kind = _get(ledger, "open_by_kind")
                line += " (" + ", ".join(f"{k} {v}" for k, v in by_kind.items()) + ")"
            line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
            print(line)
            for item in _get(conv, "skipped"):
                print(f"factpull: skipped {item[0]}: {item[1]}", file=sys.stderr)

        # 6. Project
        dmt_writer.write_project(
            model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root
        )
        entity_types = _get(model, "entity_types")
        print(
            f"Model: {len(entity_types)} entities, "
            f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
        )

        # 7. Deploy
        dmt_command = os.environ.get(DMT_ENV, "dmt")
        env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
        for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
            result = dmt_runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _dmt_failed(result)
                return 1

        # 8. Load
        batches = [
            _table_batch(record_loader, entity, profile, table, source_id, sheet)
            for entity, (source_id, sheet, table, profile) in zip(table_entities, tables)
        ]
        if conv is not None:
            batches.extend(_get(conv, "batches"))
        schema = "main" if target == "duckdb" else "public"
        try:
            counts = record_loader.load(
                target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root
            )
        except record_loader.LoadError as exc:
            print(f"factpull: load failed: {exc}", file=sys.stderr)
            return 1
        for entity in entity_types:
            name = _get(entity, "name")
            print(f"Loaded {counts.get(name, 0)} rows into {name}")

        # 9. Test
        test = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
        sys.stdout.write(_get(test, "stdout"))
        if not _get(test, "ok"):
            print("Build finished with failing tests")
            _dmt_failed(test)
            return 1

        # 10. State
        source_discovery.save_state(
            sources, os.path.join(workspace, ".factpull", "state.json")
        )
        print("Build complete")
        return 0
    except (
        fp_config.ConfigError,
        source_discovery.DiscoveryError,
        tabular_reader.TableReadError,
        dmt_runner.DmtNotFound,
    ) as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return 3
