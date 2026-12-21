"""The `factpull build` verb."""

import dataclasses
import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import sys
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")


class _ArgError(Exception):
    pass


def _g(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _parse_args(argv):
    args = list(argv)
    if args[:1] != ["build"]:
        raise _ArgError("bad argument: expected 'build'")
    workspace_dir = None
    force = False
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            force = True
            i += 1
        elif arg == "--workspace" and i + 1 < len(args):
            workspace_dir = args[i + 1]
            i += 2
        else:
            raise _ArgError(f"bad argument: {arg}")
    return workspace_dir, force


def _sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger_dir):
        for filename in filenames:
            full = os.path.join(dirpath, filename)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    h = hashlib.sha256()
    for rel, full in entries:
        h.update((rel + "\n").encode("utf-8"))
        h.update((_sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _read_build_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    for key in ("config_sha256", "ledger_sha256", "factpull"):
        if not isinstance(data.get(key), str):
            return None
    return data


def _up_to_date(sd, sources, run_dir, config_sha, ledger_dir, version, output):
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    scan = sd.compare(sources, state_path)
    if _g(scan, "new") or _g(scan, "changed") or _g(scan, "removed"):
        return False
    info = _read_build_json(build_path)
    if info is None:
        return False
    if info["config_sha256"] != config_sha:
        return False
    if info["ledger_sha256"] != _ledger_hash(ledger_dir):
        return False
    if info["factpull"] != version:
        return False
    if _g(output, "target") == "duckdb" and not os.path.exists(_g(output, "duckdb_path")):
        return False
    return True


def _delimited_loc(lines, columns):
    return lambda i, j: f"line {lines[i]}, column {columns[j]}"


def _excel_loc(lines, columns, sheet):
    return lambda i, j: f"row {lines[i]}, column {columns[j]} of sheet {sheet}"


def _pointer_loc(pointers):
    return lambda i, j: f"pointer {pointers[i][j]}"


def _log_loc(rows, columns, log_index):
    return lambda i, j: f"line {rows[i][log_index]}, field {columns[j]}"


def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _read_tables(read_sources, tab, trd, flat, lr):
    tables = []
    for source in read_sources:
        kind = _g(source, "kind")
        path = _g(source, "path")
        source_id = _g(source, "source_id")
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tab.list_sheets(path):
                    t = tab.read_table(path, sheet)
                    columns = _g(t, "columns")
                    tables.append({
                        "name": _g(t, "name"), "columns": columns, "rows": _g(t, "rows"),
                        "source_id": source_id,
                        "loc": _excel_loc(_g(t, "lines"), columns, sheet),
                    })
            else:
                t = tab.read_table(path)
                columns = _g(t, "columns")
                tables.append({
                    "name": _g(t, "name"), "columns": columns, "rows": _g(t, "rows"),
                    "source_id": source_id,
                    "loc": _delimited_loc(_g(t, "lines"), columns),
                })
        elif kind == "tree":
            for ft in flat.flatten(trd.read_tree(path), _stem(path)):
                tables.append({
                    "name": _g(ft, "name"), "columns": _g(ft, "columns"), "rows": _g(ft, "rows"),
                    "source_id": source_id, "loc": _pointer_loc(_g(ft, "pointers")),
                })
        else:
            records = _g(lr.read_log(path), "records")
            for index, ft in enumerate(flat.flatten(records, _stem(path))):
                columns = _g(ft, "columns")
                rows = _g(ft, "rows")
                if index == 0:
                    loc = _log_loc(rows, columns, columns.index("log_line"))
                else:
                    loc = _pointer_loc(_g(ft, "pointers"))
                tables.append({
                    "name": _g(ft, "name"), "columns": columns, "rows": rows,
                    "source_id": source_id, "loc": loc,
                })
    return tables


def _provenance(rl, entity, names, offset, key_index, rows_out, table):
    source_id = table["source_id"]
    loc = table["loc"]
    ncols = len(table["columns"])
    for i, row in enumerate(rows_out):
        key = "|".join(row[k] for k in key_index)
        for j in range(ncols):
            cell = row[j + offset]
            if cell is not None:
                yield rl.ProvenanceRow(
                    entity=entity, entity_key=key, field=names[j + offset],
                    source_id=source_id, location=loc(i, j), quote=cell, confidence=1.0,
                )


def _table_batches(rl, table_model, profiles, tables):
    batches = []
    for et, profile, table in zip(_g(table_model, "entity_types"), profiles, tables):
        entity = _g(et, "name")
        fields = _g(et, "fields")
        names = [_g(f, "name") for f in fields]
        types = [_g(f, "type") for f in fields]
        offset = 0 if _g(profile, "primary_key") else 1
        if offset:
            rows_out = [[str(i + 1)] + list(row) for i, row in enumerate(table["rows"])]
        else:
            rows_out = table["rows"]
        key_index = [names.index(p) for p in _g(et, "primary_key")]
        batches.append(rl.RowBatch(
            entity=entity, columns=names, types=types, rows=rows_out,
            provenance=_provenance(rl, entity, names, offset, key_index, rows_out, table),
        ))
    return batches


def _report_dmt_failure(cmd, result):
    print(f"factpull: dmt {cmd} failed (exit {_g(result, 'exit_code')})", file=sys.stderr)
    for d in _g(result, "diagnostics"):
        print(
            f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} {_g(d, 'code')}: {_g(d, 'message')}",
            file=sys.stderr,
        )


def _build(mods, workspace_dir, force, repo_root):
    fp, sd, cp, tab, trd, flat, lr, prof, tm, dw, runner, rl = mods

    workspace = fp.find_workspace(workspace_dir if workspace_dir is not None else os.getcwd())
    config = fp.load_config(workspace)
    sources_cfg = _g(config, "sources")
    output = _g(config, "output")
    model_cfg = _g(config, "model")
    extract_cfg = _g(config, "extract")

    sources = sd.discover(_g(sources_cfg, "paths"), _g(sources_cfg, "exclude"), workspace,
                          repo_root=repo_root)

    read_sources = []
    conv_sources = []
    skipped_count = 0
    for source in sources:
        kind = _g(source, "kind")
        if kind == "table":
            read_sources.append(source)
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        elif kind == "tree" and os.path.splitext(_g(source, "path"))[1].lower() in _TREE_EXTENSIONS:
            read_sources.append(source)
        elif kind == "log":
            read_sources.append(source)
        else:
            skipped_count += 1

    if not read_sources and not conv_sources:
        print("factpull: no table or conversation sources found", file=sys.stderr)
        return 1

    run_dir = os.path.join(workspace, ".factpull")
    ledger_dir = os.path.join(run_dir, "ledger")
    config_sha = _sha256_file(os.path.join(workspace, "factpull.toml"))
    version = _factpull_version()

    if not force and _up_to_date(sd, sources, run_dir, config_sha, ledger_dir, version, output):
        print("Nothing changed since the last build")
        return 0

    read_sources.sort(key=lambda s: _g(s, "source_id"))
    tables = []
    profiles = []
    table_model = None
    if read_sources:
        tables = _read_tables(read_sources, tab, trd, flat, lr)
        seen = set()
        for table in tables:
            profile = prof.profile_table(table["name"], table["source_id"], table["columns"],
                                         table["rows"])
            base = _g(profile, "name")
            name = base
            n = 2
            while name in seen:
                name = prof.shorten_name(f"{base}_{n}")
                n += 1
            if name != base:
                profile = dataclasses.replace(profile, name=name)
            seen.add(name)
            profiles.append(profile)
        rows_by_table = {_g(p, "name"): t["rows"] for p, t in zip(profiles, tables)}
        inclusions = prof.find_relationships(profiles, rows_by_table)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)

    model = table_model
    conv = None
    if conv_sources:
        reserved = []
        if table_model is not None:
            reserved = [_g(et, "name") for et in _g(table_model, "entity_types")]
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conv_tables = [
            {"source_id": t["source_id"], "entity": _g(p, "name"), "columns": t["columns"],
             "rows": t["rows"]}
            for p, t in zip(profiles, tables)
        ]
        conv = cp.build_conversations(
            conv_sources,
            model=None if _g(model_cfg, "provider") == "none" else _g(model_cfg, "extract_model"),
            cache_dir=os.path.join(run_dir, "llm"),
            max_chars=_g(extract_cfg, "chunk_chars"),
            min_confidence=_g(extract_cfg, "min_confidence"),
            reserved=reserved,
            passes=_g(extract_cfg, "passes"),
            ledger_dir=ledger_dir,
            now=now,
            tables=conv_tables,
            repo_root=repo_root,
        )
        conv_model = _g(conv, "model")
        if table_model is None:
            model = conv_model
        else:
            model = dataclasses.replace(
                table_model,
                entity_types=list(_g(table_model, "entity_types")) + list(_g(conv_model, "entity_types")),
                relationships=list(_g(table_model, "relationships")) + list(_g(conv_model, "relationships")),
            )

    print(f"Read {len(tables)} table(s) from {len(read_sources)} source(s); "
          f"skipped {skipped_count} source(s) of other kinds")
    if conv is not None:
        rejected = _g(conv, "rejected")
        line = (f"Read {_g(conv, 'conversations')} conversation(s) with {_g(conv, 'messages')} "
                f"message(s) from {_g(conv, 'sources')} source(s); {_g(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _g(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _g(conv, "ledger")
        open_count = _g(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _g(ledger, "open_by_kind").items()) + ")"
        line += f", {_g(ledger, 'accepted')} accepted, {_g(ledger, 'resolved')} resolved"
        print(line)
        for source_id, message in _g(conv, "skipped"):
            print(f"factpull: skipped {source_id}: {message}", file=sys.stderr)

    project_dir = _g(output, "project_dir")
    target = _g(output, "target")
    duckdb_path = _g(output, "duckdb_path")
    postgres_url = _g(output, "postgres_url")
    dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
    entity_types = _g(model, "entity_types")
    print(f"Model: {len(entity_types)} entities, {len(_g(model, 'relationships'))} relationships "
          f"-> {project_dir}")

    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.urlsplit(postgres_url).password or ""}
    for args in (["compile"], ["plan"], ["apply", "--allow-destructive"]):
        result = runner.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        if not _g(result, "ok"):
            _report_dmt_failure(args[0], result)
            return 1

    batches = []
    if table_model is not None:
        batches = _table_batches(rl, table_model, profiles, tables)
    if conv is not None:
        batches = batches + list(_g(conv, "batches"))
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, duckdb_path, postgres_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as error:
        print(f"factpull: load failed: {error}", file=sys.stderr)
        return 1
    for et in entity_types:
        name = _g(et, "name")
        print(f"Loaded {counts.get(name, 0)} rows into {name}")

    result = runner.run_dmt(project_dir, ["test"], dmt_command=dmt_command, env=env)
    sys.stdout.write(_g(result, "stdout"))
    if not _g(result, "ok"):
        print("Build finished with failing tests")
        _report_dmt_failure("test", result)
        return 1

    sd.save_state(sources, os.path.join(run_dir, "state.json"))
    info = {"config_sha256": config_sha, "factpull": version,
            "ledger_sha256": _ledger_hash(ledger_dir)}
    with open(os.path.join(run_dir, "build.json"), "wb") as fh:
        fh.write((json.dumps(info, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print("Build complete")
    return 0


def main(argv, *, repo_root="."):
    try:
        workspace_dir, force = _parse_args(argv)
    except _ArgError as error:
        print(f"factpull: {error}", file=sys.stderr)
        return 3

    mods = tuple(_load(slug, repo_root) for slug in (
        "fp-config", "source-discovery", "conversation-pipeline", "tabular-reader",
        "tree-reader", "tree-flattener", "log-reader", "table-profiler", "table-modeler",
        "dmt-writer", "dmt-runner", "record-loader",
    ))
    fp, sd, _cp, tab, trd, _flat, lr, _prof, _tm, _dw, runner, _rl = mods
    errors = (fp.ConfigError, sd.DiscoveryError, tab.TableReadError, trd.TreeReadError,
              lr.LogReadError, runner.DmtNotFound)
    try:
        return _build(mods, workspace_dir, force, repo_root)
    except errors as error:
        print(f"factpull: {error}", file=sys.stderr)
        return 3
    except Exception as error:
        if not any(c.__name__ == "LlmError" for c in type(error).__mro__):
            raise
        print(f"factpull: model call failed ({getattr(error, 'category')}): {error}",
              file=sys.stderr)
        return 1
