"""The `factpull build` verb: tables -> model -> dmt project -> load -> test."""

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


def _load_dep(slug, repo_root):
    module_name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _err(text):
    print(text, file=sys.stderr)


def _report_dmt_failure(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    for diag in _get(result, "diagnostics"):
        _err(
            f"  {_get(diag, 'path')}:{_get(diag, 'line')}: "
            f"{_get(diag, 'severity')} {_get(diag, 'code')}: {_get(diag, 'message')}"
        )


def _build_batch(record_loader, entity, info):
    table, source_id, sheet, surrogate = info
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    field_names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    pk_idx = [field_names.index(k) for k in _get(entity, "primary_key")]
    source_names = list(_get(table, "columns"))
    offset = 1 if surrogate else 0
    suffix = f" of sheet {sheet}" if sheet is not None else ""
    rows = []
    provenance = []
    ProvenanceRow = record_loader.ProvenanceRow
    for n, cells in enumerate(_get(table, "rows"), 1):
        row = ([str(n)] if surrogate else []) + list(cells)
        rows.append(row)
        key = "|".join(row[i] for i in pk_idx)
        for j, cell in enumerate(cells):
            if cell is None:
                continue
            provenance.append(
                ProvenanceRow(
                    entity=name,
                    entity_key=key,
                    field=field_names[j + offset],
                    source_id=source_id,
                    location=f"row {n}, column {source_names[j]}{suffix}",
                    quote=cell,
                    confidence=1.0,
                )
            )
    return record_loader.RowBatch(
        entity=name, columns=field_names, types=types, rows=rows, provenance=provenance
    )


def main(argv, *, repo_root="."):
    fp_config = _load_dep("fp-config", repo_root)
    source_discovery = _load_dep("source-discovery", repo_root)
    tabular_reader = _load_dep("tabular-reader", repo_root)
    table_profiler = _load_dep("table-profiler", repo_root)
    table_modeler = _load_dep("table-modeler", repo_root)
    dmt_writer = _load_dep("dmt-writer", repo_root)
    dmt_runner = _load_dep("dmt-runner", repo_root)
    record_loader = _load_dep("record-loader", repo_root)

    args = list(argv)
    rest = args[1:]
    if not args or args[0] != "build" or not (
        rest == [] or (len(rest) == 2 and rest[0] == "--workspace")
    ):
        _err(f"factpull: bad arguments: {' '.join(args)}")
        return 3
    start = rest[1] if rest else os.getcwd()

    try:
        # 1. Workspace
        workspace = fp_config.find_workspace(start)
        config = fp_config.load_config(workspace)
        sources_cfg = _get(config, "sources")
        output = _get(config, "output")

        # 2. Sources
        sources = source_discovery.discover(
            _get(sources_cfg, "paths"),
            _get(sources_cfg, "exclude"),
            workspace,
            repo_root=repo_root,
        )
        table_sources = sorted(
            (s for s in sources if _get(s, "kind") == "table"),
            key=lambda s: _get(s, "source_id"),
        )
        skipped = len(sources) - len(table_sources)
        if not table_sources:
            _err("factpull: no table sources found")
            return 1

        # 3. Tables
        tables = []  # (table, source_id, sheet)
        for src in table_sources:
            path = _get(src, "path")
            source_id = _get(src, "source_id")
            if path.lower().endswith(".xlsx"):
                for sheet in tabular_reader.list_sheets(path):
                    tables.append((tabular_reader.read_table(path, sheet), source_id, sheet))
            else:
                tables.append((tabular_reader.read_table(path), source_id, None))
    except (
        fp_config.ConfigError,
        source_discovery.DiscoveryError,
        tabular_reader.TableReadError,
    ) as exc:
        _err(f"factpull: {exc}")
        return 3

    print(
        f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )

    # 4. Profiles
    profiles = []
    rows_by_table = {}
    info_by_name = {}
    for table, source_id, sheet in tables:
        profile = table_profiler.profile_table(
            _get(table, "name"), source_id, _get(table, "columns"), _get(table, "rows")
        )
        base = _get(profile, "name")
        name = base
        n = 2
        while name in rows_by_table:
            name = f"{base}_{n}"
            n += 1
        _set(profile, "name", name)
        profiles.append(profile)
        rows_by_table[name] = _get(table, "rows")
        info_by_name[name] = (table, source_id, sheet, not _get(profile, "primary_key"))
    inclusions = table_profiler.find_relationships(profiles, rows_by_table)

    # 5. Model
    model = table_modeler.build_model(profiles, inclusions, repo_root=repo_root)
    entities = _get(model, "entity_types")

    # 6. Project
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    dmt_writer.write_project(
        model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root
    )
    print(
        f"Model: {len(entities)} entities, {len(_get(model, 'relationships'))} "
        f"relationships -> {project_dir}"
    )

    # 7. Deploy
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    try:
        for cmd in ("compile", "plan", "apply"):
            result = dmt_runner.run_dmt(project_dir, [cmd], dmt_command=dmt_command, env=env)
            if not _get(result, "ok"):
                _report_dmt_failure(cmd, result)
                return 1

        # 8. Load
        schema = "main" if target == "duckdb" else "public"
        batches = [
            _build_batch(record_loader, e, info_by_name[_get(e, "name")]) for e in entities
        ]
        try:
            counts = record_loader.load(
                target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root
            )
        except record_loader.LoadError as exc:
            _err(f"factpull: load failed: {exc}")
            return 1
        for e in entities:
            ename = _get(e, "name")
            print(f"Loaded {_get(counts, ename)} rows into {ename}")

        # 9. Test
        result = dmt_runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    except dmt_runner.DmtNotFound as exc:
        _err(f"factpull: {exc}")
        return 3

    sys.stdout.write(_get(result, "stdout"))
    if not _get(result, "ok"):
        print("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    # 10. State
    source_discovery.save_state(sources, os.path.join(workspace, ".factpull", "state.json"))
    print("Build complete")
    return 0
