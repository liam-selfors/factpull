"""The `factpull build` verb."""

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
_BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")
_EMPTY_NOTE = "factpull: the tables are empty until the next successful build"


class _ArgError(Exception):
    pass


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
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen":
        parent = os.path.dirname(directory)
        if parent == directory:
            return directory
        directory = parent
    return os.path.dirname(directory)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = getattr(sys.modules.get(name), "__file__", None)
    if existing and os.path.realpath(existing) == os.path.realpath(path):
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _fail(code, message):
    _err(f"factpull: {message}")
    return code


def _parse_args(argv):
    if not argv or argv[0] != "build":
        raise _ArgError("usage: factpull build [--workspace DIR] [--force]")
    start = None
    force = False
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg == "--force":
            force = True
        elif arg == "--workspace":
            if index + 1 >= len(argv):
                raise _ArgError("--workspace needs a directory")
            start = argv[index + 1]
            index += 1
        else:
            raise _ArgError(f"unknown argument: {arg}")
        index += 1
    return start, force


def _file_sha256(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for file_name in files:
            full = os.path.join(root, file_name)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    digest = hashlib.sha256()
    for rel, full in entries:
        digest.update((rel + "\n").encode("utf-8"))
        digest.update((_file_sha256(full) + "\n").encode("utf-8"))
    return digest.hexdigest()


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except ValueError:
        return None
    if isinstance(record, dict) and all(isinstance(record.get(key), str) for key in _BUILD_KEYS):
        return record
    return None


def _up_to_date(sd, sources, paths, target, duckdb_path):
    if not os.path.exists(paths["state"]):
        return False
    record = _read_build(paths["build"])
    if record is None:
        return False
    scan = sd.compare(sources, paths["state"])
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    return (
        record["config_sha256"] == _file_sha256(paths["config"])
        and record["ledger_sha256"] == _ledger_hash(paths["ledger"])
        and record["factpull"] == _version()
        and (target != "duckdb" or os.path.exists(duckdb_path))
    )


def _from_table(source_id, table, style, sheet):
    return {
        "source_id": source_id,
        "name": _get(table, "name"),
        "columns": _get(table, "columns"),
        "rows": _get(table, "rows"),
        "lines": _get(table, "lines"),
        "pointers": None,
        "style": style,
        "sheet": sheet,
    }


def _from_flat(source_id, table, style):
    return {
        "source_id": source_id,
        "name": _get(table, "name"),
        "columns": _get(table, "columns"),
        "rows": _get(table, "rows"),
        "lines": None,
        "pointers": _get(table, "pointers"),
        "style": style,
        "sheet": None,
    }


def _read_tables(readable, tab, tree, log, flat):
    tables = []
    for source in readable:
        kind = _get(source, "kind")
        path = _get(source, "path")
        source_id = _get(source, "source_id")
        stem = os.path.splitext(os.path.basename(path))[0]
        if kind == "table":
            if os.path.splitext(path)[1].lower() == ".xlsx":
                for sheet in tab.list_sheets(path):
                    tables.append(_from_table(source_id, tab.read_table(path, sheet), "excel", sheet))
            else:
                tables.append(_from_table(source_id, tab.read_table(path), "delimited", None))
        elif kind == "tree":
            for table in flat.flatten(tree.read_tree(path), stem):
                tables.append(_from_flat(source_id, table, "pointer"))
        else:
            records = _get(log.read_log(path), "records")
            for number, table in enumerate(flat.flatten(records, stem)):
                tables.append(_from_flat(source_id, table, "pointer" if number else "log"))
    return tables


def _combine(first, second):
    entity_types = list(_get(first, "entity_types")) + list(_get(second, "entity_types"))
    relationships = list(_get(first, "relationships")) + list(_get(second, "relationships"))
    if isinstance(first, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return type(first)(entity_types=entity_types, relationships=relationships)


def _location(table, i, j, source_name, cells, log_index):
    style = table["style"]
    if style == "delimited":
        return f"line {table['lines'][i]}, column {source_name}"
    if style == "excel":
        return f"row {table['lines'][i]}, column {source_name} of sheet {table['sheet']}"
    if style == "log":
        return f"line {cells[log_index]}, field {source_name}"
    return f"pointer {table['pointers'][i][j]}"


def _provenance(row_class, entity, fields, key_index, rows, table, source_names):
    log_index = table["columns"].index("log_line") if table["style"] == "log" else None
    source_id = table["source_id"]
    for i, (row, cells) in enumerate(zip(rows, table["rows"])):
        key = "|".join(row[k] for k in key_index)
        for j, cell in enumerate(cells):
            if cell is not None:
                yield row_class(
                    entity=entity,
                    entity_key=key,
                    field=fields[j],
                    source_id=source_id,
                    location=_location(table, i, j, source_names[j], cells, log_index),
                    quote=cell,
                    confidence=1.0,
                )


def _table_batch(rl, table, profile, entity):
    name = _get(entity, "name")
    fields = _get(entity, "fields")
    columns = [_get(field, "name") for field in fields]
    types = [_get(field, "type") for field in fields]
    if _get(profile, "primary_key"):
        offset = 0
        rows = table["rows"]
    else:
        offset = 1
        rows = [[str(number), *row] for number, row in enumerate(table["rows"], 1)]
    key_index = [columns.index(key) for key in _get(entity, "primary_key")]
    source_names = [_get(column, "source_name") for column in _get(profile, "columns")]
    provenance = _provenance(
        rl.ProvenanceRow, name, columns[offset:], key_index, rows, table, source_names
    )
    return rl.RowBatch(entity=name, columns=columns, types=types, rows=rows, provenance=provenance)


def _plan_steps(path):
    try:
        with open(path, encoding="utf-8") as handle:
            plan = json.load(handle)
    except (OSError, ValueError):
        return []
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return []
    return [step for step in plan["steps"] if isinstance(step, dict)]


def _needs_room(step):
    kind = step.get("kind")
    details = [reason.get("detail") or {} for reason in step.get("reasons") or []]
    if kind == "add_column":
        return any(detail.get("requires_empty_table") is True for detail in details)
    if kind == "alter_column_type":
        return not all(detail.get("change") == "widening" for detail in details)
    if kind == "alter_column_nullable":
        return any(detail.get("nullable") is False for detail in details)
    return kind in ("add_constraint", "rebuild_table")


def _table_name(step):
    return step["relation_key"].split(".", 1)[1]


def _make_room(rl, project_dir, model, postgres_url, build_path, repo_root):
    steps = _plan_steps(os.path.join(project_dir, "target", "plan.json"))
    needing = [step for step in steps if _needs_room(step)]
    if not needing:
        return []
    changed = []
    for step in needing:
        if step.get("relation_key"):
            name = _table_name(step)
            if name not in changed:
                changed.append(name)
    tables = [_get(entity, "name") for entity in _get(model, "entity_types")]
    tables += [
        _table_name(step)
        for step in steps
        if step.get("kind") == "drop_table" and step.get("relation_key")
    ]
    _remove(build_path)
    return rl.empty_tables(postgres_url, "public", changed, tables, repo_root=repo_root)


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    diagnostics = _get(result, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            _err(
                f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                f"{_get(d, 'code')}: {_get(d, 'message')}"
            )
    else:
        text = _get(result, "stderr") + "\n" + _get(result, "stdout")
        lines = [line for line in text.splitlines() if line.strip()]
        for line in lines[-20:]:
            _err("  " + line)
    return 1


def _password(url):
    return urllib.parse.unquote(urllib.parse.urlsplit(url).password or "")


def _is_llm_error(error):
    return any(cls.__name__ == "LlmError" for cls in type(error).__mro__)


def main(argv, *, repo_root="."):
    try:
        start, force = _parse_args(argv)
    except _ArgError as error:
        return _fail(3, str(error))

    fc = _load("fp-config", repo_root)
    try:
        workspace = fc.find_workspace(start or os.getcwd())
        config = fc.load_config(workspace)
    except fc.ConfigError as error:
        return _fail(3, str(error))

    sources_cfg = _get(config, "sources")
    output = _get(config, "output")
    target = _get(output, "target")
    project_dir = _get(output, "project_dir")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    run_dir = os.path.join(workspace, ".factpull")
    paths = {
        "state": os.path.join(run_dir, "state.json"),
        "build": os.path.join(run_dir, "build.json"),
        "ledger": os.path.join(run_dir, "ledger"),
        "config": os.path.join(workspace, "factpull.toml"),
    }

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(
            _get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace, repo_root=repo_root
        )
    except sd.DiscoveryError as error:
        return _fail(3, str(error))
    cp = _load("conversation-pipeline", repo_root)
    readable = []
    conversations = []
    skipped = 0
    for source in sorted(sources, key=lambda s: _get(s, "source_id")):
        kind = _get(source, "kind")
        if kind == "table":
            readable.append(source)
        elif cp.is_conversation_source(source):
            conversations.append(source)
        elif kind == "tree" and os.path.splitext(_get(source, "path"))[1].lower() in _TREE_EXTENSIONS:
            readable.append(source)
        elif kind == "log":
            readable.append(source)
        else:
            skipped += 1
    if not readable and not conversations:
        return _fail(1, "no table or conversation sources found")

    # Step 2a: up to date.
    if not force and _up_to_date(sd, sources, paths, target, duckdb_path):
        _out("Nothing changed since the last build")
        return 0

    # Steps 3 to 5: tables, profiles, model.
    tables = []
    profiles = []
    table_model = None
    if readable:
        tab = _load("tabular-reader", repo_root)
        tree = _load("tree-reader", repo_root)
        log = _load("log-reader", repo_root)
        flat = _load("tree-flattener", repo_root)
        try:
            tables = _read_tables(readable, tab, tree, log, flat)
        except (tab.TableReadError, tree.TreeReadError, log.LogReadError) as error:
            return _fail(3, str(error))
        tp = _load("table-profiler", repo_root)
        used = set()
        for table in tables:
            profile = tp.profile_table(table["name"], table["source_id"], table["columns"], table["rows"])
            base = _get(profile, "name")
            name = base
            number = 1
            while name in used:
                number += 1
                name = tp.shorten_name(f"{base}_{number}")
            _set(profile, "name", name)
            used.add(name)
            table["entity"] = name
            profiles.append(profile)
        rows_by_table = {table["entity"]: table["rows"] for table in tables}
        inclusions = tp.find_relationships(profiles, rows_by_table)
        table_model = _load("table-modeler", repo_root).build_model(
            profiles, inclusions, repo_root=repo_root
        )

    # Step 5a: conversations.
    model = table_model
    conv = None
    if conversations:
        model_cfg = _get(config, "model")
        extract = _get(config, "extract")
        reserved = (
            [_get(entity, "name") for entity in _get(table_model, "entity_types")]
            if table_model is not None
            else []
        )
        try:
            conv = cp.build_conversations(
                conversations,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=os.path.join(run_dir, "llm"),
                max_chars=_get(extract, "chunk_chars"),
                min_confidence=_get(extract, "min_confidence"),
                reserved=reserved,
                passes=_get(extract, "passes"),
                ledger_dir=paths["ledger"],
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=[
                    {
                        "source_id": table["source_id"],
                        "entity": table["entity"],
                        "columns": table["columns"],
                        "rows": table["rows"],
                    }
                    for table in tables
                ],
                repo_root=repo_root,
            )
        except Exception as error:
            if not _is_llm_error(error):
                raise
            return _fail(1, f"model call failed ({error.category}): {error}")
        conv_model = _get(conv, "model")
        model = conv_model if table_model is None else _combine(table_model, conv_model)

    _out(
        f"Read {len(tables)} table(s) from {len(readable)} source(s); "
        f"skipped {skipped} source(s) of other kinds"
    )
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
            f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
            f"{rejected} rejected"
        )
        if rejected:
            line += " (" + ", ".join(
                f"{reason} {count}" for reason, count in _get(conv, "rejected_by_reason").items()
            ) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        open_text = f"{opened} open"
        if opened:
            open_text += " (" + ", ".join(
                f"{kind} {count}" for kind, count in _get(ledger, "open_by_kind").items()
            ) + ")"
        _out(
            f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
            f"{_get(ledger, 'resolved')} resolved"
        )
        for source_id, message in _get(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")

    # Step 6: project.
    dw = _load("dmt-writer", repo_root)
    if target == "duckdb":
        db_path = duckdb_path + ".next"
        _remove(db_path)
        _remove(db_path + ".wal")
    else:
        db_path = duckdb_path
    dw.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
    _out(
        f"Model: {len(_get(model, 'entity_types'))} entities, "
        f"{len(_get(model, 'relationships'))} relationships -> {project_dir}"
    )

    rn = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)
    dmt = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": _password(postgres_url)}
    emptied = False

    def run(args):
        return rn.run_dmt(project_dir, args, dmt_command=dmt, env=env)

    def deploy_and_load():
        nonlocal emptied
        # Step 7: compile and plan.
        for args in (["compile"], ["plan"]):
            result = run(args)
            if not _get(result, "ok"):
                return _dmt_failed(args[0], result)
        # Step 7a: make room.
        if target == "postgres":
            try:
                names = _make_room(rl, project_dir, model, postgres_url, paths["build"], repo_root)
            except rl.LoadError as error:
                return _fail(1, f"load failed: {error}")
            if names:
                _out(
                    f"Emptied {len(names)} table(s) whose rows may not fit the new model: "
                    f"{', '.join(names)}; they stay empty until a build succeeds"
                )
                emptied = True
        result = run(["apply", "--allow-destructive"])
        if not _get(result, "ok"):
            return _dmt_failed("apply", result)
        # Step 8: load.
        batches = []
        if table_model is not None:
            for table, profile, entity in zip(tables, profiles, _get(table_model, "entity_types")):
                batches.append(_table_batch(rl, table, profile, entity))
        if conv is not None:
            batches.extend(_get(conv, "batches"))
        schema = "main" if target == "duckdb" else "public"
        try:
            counts = rl.load(target, db_path, postgres_url, schema, batches, repo_root=repo_root)
        except rl.LoadError as error:
            return _fail(1, f"load failed: {error}")
        for entity in _get(model, "entity_types"):
            name = _get(entity, "name")
            _out(f"Loaded {_get(counts, name)} rows into {name}")
        return None

    test = None
    try:
        code = deploy_and_load()
        if code is None:
            # Step 9: test.
            test = run(["test"])
    except rn.DmtNotFound as error:
        code = _fail(3, str(error))
    if code is not None:
        if target == "duckdb":
            _remove(db_path)
            _remove(db_path + ".wal")
            dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)
        if emptied:
            _err(_EMPTY_NOTE)
        return code

    sys.stdout.write(_get(test, "stdout"))
    sys.stdout.flush()

    # Step 9a: swap.
    if target == "duckdb":
        _remove(duckdb_path + ".wal")
        os.replace(db_path, duckdb_path)
        if os.path.exists(db_path + ".wal"):
            os.replace(db_path + ".wal", duckdb_path + ".wal")
        dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)

    if not _get(test, "ok"):
        _dmt_failed("test", test)
        _out("Build finished with failing tests")
        return 1

    # Step 10: state.
    sd.save_state(sources, paths["state"])
    record = {
        "config_sha256": _file_sha256(paths["config"]),
        "factpull": _version(),
        "ledger_sha256": _ledger_hash(paths["ledger"]),
    }
    with open(paths["build"], "w", encoding="utf-8") as handle:
        handle.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    _out("Build complete")
    return 0
