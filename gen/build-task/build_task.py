"""The `factpull build` verb: tables to a deployed, loaded and tested dmt project."""

import importlib.util
import os
import sys
from urllib.parse import urlparse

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
    module = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root() or repo_root, "gen", slug)
    path = os.path.realpath(os.path.join(base, module + ".py"))
    existing = sys.modules.get(module)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


def _err(message):
    print(message, file=sys.stderr)


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for d in _get(result, "diagnostics"):
        _err(
            f"  {_get(d, 'path')}:{_get(d, 'line')}: "
            f"{_get(d, 'severity')} {_get(d, 'code')}: {_get(d, 'message')}"
        )


def _batch(record_loader, entity, source_id, table, sheet):
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    headers = _get(table, "columns")
    offset = len(columns) - len(headers)
    pk_idx = [columns.index(k) for k in _get(entity, "primary_key")]
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    rows = []
    provenance = []
    for n, cells in enumerate(_get(table, "rows"), start=1):
        row = ([str(n)] if offset else []) + list(cells)
        rows.append(row)
        key = "|".join(row[i] for i in pk_idx)
        for j, cell in enumerate(cells):
            if cell is None:
                continue
            provenance.append(record_loader.ProvenanceRow(
                entity=name,
                entity_key=key,
                field=columns[j + offset],
                source_id=source_id,
                location=f"row {n}, column {headers[j]}{suffix}",
                quote=cell,
                confidence=1.0,
            ))
    return record_loader.RowBatch(
        entity=name, columns=columns, types=types, rows=rows, provenance=provenance
    )


def main(argv, *, repo_root="."):
    args = list(argv)
    if not args or args[0] != "build" or not (
        len(args) == 1 or (len(args) == 3 and args[1] == "--workspace")
    ):
        _err(f"factpull: bad arguments: {' '.join(args)}")
        return 3
    start = args[2] if len(args) == 3 else os.getcwd()

    fp_config = _load("fp-config", repo_root)
    source_discovery = _load("source-discovery", repo_root)
    tabular_reader = _load("tabular-reader", repo_root)
    table_profiler = _load("table-profiler", repo_root)
    table_modeler = _load("table-modeler", repo_root)
    dmt_writer = _load("dmt-writer", repo_root)
    dmt_runner = _load("dmt-runner", repo_root)
    record_loader = _load("record-loader", repo_root)

    usage_errors = (
        fp_config.ConfigError,
        source_discovery.DiscoveryError,
        tabular_reader.TableReadError,
        dmt_runner.DmtNotFound,
    )
    try:
        # 1. Workspace
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        output = _get(config, "output")

        # 2. Sources
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace,
            repo_root=repo_root,
        )
        table_sources = sorted(
            (s for s in sources if _get(s, "kind") == "table"),
            key=lambda s: _get(s, "source_id"),
        )
        if not table_sources:
            _err("factpull: no table sources found")
            return 1

        # 3. Tables
        tables = []
        for source in table_sources:
            path = _get(source, "path")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tabular_reader.list_sheets(path):
                    tables.append((source, tabular_reader.read_table(path, sheet), sheet))
            else:
                tables.append((source, tabular_reader.read_table(path), None))
        print(
            f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
            f"skipped {len(sources) - len(table_sources)} source(s) of other kinds"
        )

        # 4. Profiles
        profiles = []
        by_name = {}
        rows_by_table = {}
        for source, table, sheet in tables:
            source_id = _get(source, "source_id")
            profile = table_profiler.profile_table(
                _get(table, "name"), source_id, _get(table, "columns"), _get(table, "rows")
            )
            base = _get(profile, "name")
            name = base
            k = 2
            while name in by_name:
                name = f"{base}_{k}"
                k += 1
            _set(profile, "name", name)
            profiles.append(profile)
            by_name[name] = (source_id, table, sheet)
            rows_by_table[name] = _get(table, "rows")
        inclusions = table_profiler.find_relationships(profiles, rows_by_table)

        # 5. Model
        model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)

        # 6. Project
        project_dir = _get(output, "project_dir")
        target = _get(output, "target")
        duckdb_path = _get(output, "duckdb_path")
        postgres_url = _get(output, "postgres_url")
        dmt_writer.write_project(
            model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root
        )
        entities = _get(model, "entity_types")
        print(
            f"Model: {len(entities)} entities, "
            f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
        )

        # 7. Deploy
        dmt_command = os.environ.get(DMT_ENV, "dmt")
        env = {"FACTPULL_PG_PASSWORD": urlparse(postgres_url).password or ""}
        for cmd in ("compile", "plan", "apply"):
            result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _dmt_failed(cmd, result)
                return 1

        # 8. Load
        batches = []
        for entity in entities:
            source_id, table, sheet = by_name[_get(entity, "name")]
            batches.append(_batch(record_loader, entity, source_id, table, sheet))
        schema = "main" if target == "duckdb" else "public"
        try:
            counts = record_loader.load(
                target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root
            )
        except record_loader.LoadError as exc:
            _err(f"factpull: load failed: {exc}")
            return 1
        for entity in entities:
            name = _get(entity, "name")
            print(f"Loaded {_get(counts, name)} rows into {name}")

        # 9. Test
        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
        sys.stdout.write(_get(result, "stdout"))
        if not _get(result, "ok"):
            print("Build finished with failing tests")
            _dmt_failed("test", result)
            return 1

        # 10. State
        source_discovery.save_state(
            sources, os.path.join(workspace, ".factpull", "state.json")
        )
        print("Build complete")
        return 0
    except usage_errors as exc:
        _err(f"factpull: {exc}")
        return 3
