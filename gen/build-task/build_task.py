"""The ``factpull build`` verb."""

import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")

_CATALOG = (
    ("duckdb_tables()", "", "table", "table_name"),
    ("duckdb_views()", "", "view", "view_name"),
    ("duckdb_sequences()", "", "sequence", "sequence_name"),
    ("duckdb_functions()", " WHERE function_type IN ('macro', 'table_macro')", "macro", "function_name"),
    ("duckdb_indexes()", "", "index", "index_name"),
    ("duckdb_types()", "", "type", "type_name"),
    ("duckdb_schemas()", "", "schema", "schema_name"),
)

_EMPTY_NOTE = "factpull: the tables are empty until the next successful build"


# ---------------------------------------------------------------------------
# Dependency loading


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
    module = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module + ".py")
    existing = sys.modules.get(module)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(module, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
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


# ---------------------------------------------------------------------------
# Helpers


class _ArgError(Exception):
    pass


def _err(text):
    print(text, file=sys.stderr)


def _parse_args(argv):
    opts = {"workspace": None, "force": False, "replace": False}
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--force":
            opts["force"] = True
        elif a == "--replace":
            opts["replace"] = True
        elif a == "--workspace" and i + 1 < len(args):
            opts["workspace"] = args[i + 1]
            i += 1
        else:
            raise _ArgError(f"bad argument: {a}")
        i += 1
    return opts


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for dirpath, _dirnames, filenames in os.walk(ledger_dir):
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    h = hashlib.sha256()
    for rel, full in entries:
        h.update((rel + "\n").encode("utf-8"))
        h.update((_sha256_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    for key in ("config_sha256", "ledger_sha256", "factpull"):
        if not isinstance(data.get(key), str):
            return None
    return data


def _up_to_date(sd, sources, state_path, build_path, config_sha, ledger_dir, target, duckdb_path):
    if not (os.path.isfile(state_path) and os.path.isfile(build_path)):
        return False
    info = _read_build_json(build_path)
    if info is None:
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    if info["config_sha256"] != config_sha:
        return False
    if info["ledger_sha256"] != _ledger_hash(ledger_dir):
        return False
    if info["factpull"] != _factpull_version():
        return False
    return target != "duckdb" or os.path.exists(duckdb_path)


def _model_tables(project_dir):
    import yaml

    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        return set()
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(entities, list):
        return set()
    return {(e.get("schema"), e.get("name")) for e in entities if isinstance(e, dict)}


def _other_objects(duckdb_path, project_dir):
    import duckdb

    owned = _model_tables(project_dir)
    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]
        for fn, where, kind, col in _CATALOG:
            cur = con.execute(f"SELECT * FROM {fn}{where}")
            names = [d[0] for d in cur.description]
            for row in cur.fetchall():
                rec = dict(zip(names, row))
                if rec.get("database_name") != db or rec.get("internal"):
                    continue
                schema = rec["schema_name"]
                if kind == "schema":
                    if schema != "main":
                        found.add(f"{schema} (schema)")
                    continue
                name = rec[col]
                if kind == "table" and (
                    (schema, name) in owned
                    or (schema == "main" and (name == "factpull_provenance" or name.startswith("dmt_")))
                ):
                    continue
                found.add(f"{schema}.{name} ({kind})")
    finally:
        con.close()
    return sorted(found)


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


def _put_back(project_dir, backup):
    if os.path.exists(project_dir):
        shutil.rmtree(project_dir)
    if backup is not None:
        os.replace(backup, project_dir)


def _read_plan(project_dir):
    try:
        with open(os.path.join(project_dir, "target", "plan.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _refused_tables(project_dir, result, entity_names):
    if _get(result, "exit_code") != 2:
        return []
    plan = _read_plan(project_dir)
    refusals = plan.get("refusals") if isinstance(plan, dict) else None
    if not isinstance(refusals, list) or not refusals:
        return []
    tables = []
    for item in refusals:
        if not isinstance(item, dict):
            return []
        schema, _, table = str(item.get("relation_key")).partition(".")
        if item.get("code") != "E501" or schema != "public" or table not in entity_names:
            return []
        if table not in tables:
            tables.append(table)
    return tables


def _needs_room(kind, details):
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _room(plan):
    needed = False
    changed = []
    dropped = []
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return needed, changed, dropped
    for step in plan["steps"]:
        kind = step.get("kind")
        key = step.get("relation_key")
        table = key.partition(".")[2] if isinstance(key, str) else None
        details = [r.get("detail") or {} for r in step.get("reasons") or []]
        if kind == "drop_table" and table is not None:
            dropped.append(table)
        if _needs_room(kind, details):
            needed = True
            if table is not None and table not in changed:
                changed.append(table)
    return needed, changed, dropped


def _report(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    diags = _get(result, "diagnostics")
    if diags:
        for d in diags:
            _err(
                f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                f"{_get(d, 'code')}: {_get(d, 'message')}"
            )
        return
    text = (_get(result, "stderr") or "") + "\n" + (_get(result, "stdout") or "")
    lines = [line for line in text.splitlines() if line.strip()]
    for line in lines[-20:]:
        _err("  " + line)


def _is_llm_error(exc):
    return any(c.__name__ == "LlmError" for c in type(exc).__mro__)


def _merge_model(base, extra):
    merged = __import__("copy").copy(base)
    _set(merged, "entity_types", list(_get(base, "entity_types")) + list(_get(extra, "entity_types")))
    _set(merged, "relationships", list(_get(base, "relationships")) + list(_get(extra, "relationships")))
    return merged


def _pointer_location(pointer):
    return "document root" if pointer == "" else f"pointer {pointer}"


def _locator(t):
    kind = t["kind"]
    headers = t["columns"]
    if kind == "delimited":
        lines = t["lines"]
        return lambda i, j, cell: (f"line {lines[i]}, column {headers[j]}", cell)
    if kind == "excel":
        lines = t["lines"]
        sheet = t["sheet"]
        return lambda i, j, cell: (f"row {lines[i]}, column {headers[j]} of sheet {sheet}", cell)
    if kind == "log":
        rows = t["rows"]
        written = t["written"]
        k = headers.index("log_line")
        return lambda i, j, cell: (
            f"line {rows[i][k]}, field {headers[j]}",
            written[i].get(headers[j], cell),
        )
    pointers = t["pointers"]
    return lambda i, j, cell: (_pointer_location(pointers[i][j]), cell)


def _provenance(row_cls, entity, names, pk_idx, surrogate, source_id, rows, where):
    for i, row in enumerate(rows):
        key = str(i + 1) if surrogate else "|".join(row[k] for k in pk_idx)
        for j, cell in enumerate(row):
            if cell is not None:
                location, quote = where(i, j, cell)
                yield row_cls(
                    entity=entity,
                    entity_key=key,
                    field=names[j],
                    source_id=source_id,
                    location=location,
                    quote=quote,
                    confidence=1.0,
                )


def _table_batch(rl, entity_type, profile, t):
    entity = _get(entity_type, "name")
    fields = _get(entity_type, "fields")
    surrogate = not _get(profile, "primary_key")
    offset = 1 if surrogate else 0
    all_names = [_get(f, "name") for f in fields]
    types = [_get(f, "type") for f in fields]
    names = all_names[offset:]
    pk_idx = [] if surrogate else [names.index(k) for k in _get(entity_type, "primary_key")]
    rows = t["rows"]
    out_rows = [[str(i + 1)] + list(row) for i, row in enumerate(rows)] if surrogate else rows
    return rl.RowBatch(
        entity=entity,
        columns=all_names,
        types=types,
        rows=out_rows,
        provenance=_provenance(
            rl.ProvenanceRow, entity, names, pk_idx, surrogate, t["source_id"], rows, _locator(t)
        ),
    )


def _read_tables(read_sources, repo_root):
    tr = _load("tabular-reader", repo_root)
    tree_reader = _load("tree-reader", repo_root)
    lr = _load("log-reader", repo_root)
    tf = _load("tree-flattener", repo_root)
    errors = (tr.TableReadError, tree_reader.TreeReadError, lr.LogReadError)
    tables = []
    try:
        for s in read_sources:
            kind = _get(s, "kind")
            path = _get(s, "path")
            sid = _get(s, "source_id")
            stem = os.path.splitext(os.path.basename(path))[0]
            if kind == "table":
                if os.path.splitext(path)[1].lower() == ".xlsx":
                    for sheet in tr.list_sheets(path):
                        t = tr.read_table(path, sheet)
                        tables.append({
                            "kind": "excel", "sheet": sheet, "source_id": sid,
                            "name": _get(t, "name"), "columns": _get(t, "columns"),
                            "rows": _get(t, "rows"), "lines": _get(t, "lines"),
                        })
                else:
                    t = tr.read_table(path)
                    tables.append({
                        "kind": "delimited", "source_id": sid,
                        "name": _get(t, "name"), "columns": _get(t, "columns"),
                        "rows": _get(t, "rows"), "lines": _get(t, "lines"),
                    })
            elif kind == "tree":
                for ft in tf.flatten(tree_reader.read_tree(path), stem):
                    tables.append({
                        "kind": "tree", "source_id": sid, "name": _get(ft, "name"),
                        "columns": _get(ft, "columns"), "rows": _get(ft, "rows"),
                        "pointers": _get(ft, "pointers"),
                    })
            else:
                read = lr.read_log(path)
                for n, ft in enumerate(tf.flatten(_get(read, "records"), stem)):
                    tables.append({
                        "kind": "log" if n == 0 else "tree", "source_id": sid,
                        "name": _get(ft, "name"), "columns": _get(ft, "columns"),
                        "rows": _get(ft, "rows"), "pointers": _get(ft, "pointers"),
                        "written": _get(read, "written"),
                    })
    except errors as e:
        return None, str(e)
    return tables, None


# ---------------------------------------------------------------------------
# Main


def main(argv, *, repo_root="."):
    try:
        opts = _parse_args(argv)
    except _ArgError as e:
        _err(f"factpull: {e}")
        return 3

    # Step 1: workspace.
    cfg = _load("fp-config", repo_root)
    try:
        workspace = cfg.find_workspace(opts["workspace"] or os.getcwd())
        config = cfg.load_config(workspace)
    except cfg.ConfigError as e:
        _err(f"factpull: {e}")
        return 3
    ws = _get(config, "workspace")
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output = _get(config, "output")
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    fp_dir = os.path.join(ws, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    ledger_dir = os.path.join(fp_dir, "ledger")
    cache_dir = os.path.join(fp_dir, "llm")

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), ws, repo_root=repo_root)
    except sd.DiscoveryError as e:
        _err(f"factpull: {e}")
        return 3
    cp = _load("conversation-pipeline", repo_root)
    read_sources = []
    conv_sources = []
    other = 0
    for s in sources:
        kind = _get(s, "kind")
        if kind == "table":
            read_sources.append(s)
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTENSIONS:
            read_sources.append(s)
        elif kind == "log":
            read_sources.append(s)
        else:
            other += 1
    if not read_sources and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1
    read_sources.sort(key=lambda s: _get(s, "source_id"))

    # Step 2a: up to date.
    config_sha = _sha256_file(os.path.join(ws, "factpull.toml"))
    if not opts["force"] and _up_to_date(
        sd, sources, state_path, build_path, config_sha, ledger_dir, target, duckdb_path
    ):
        print("Nothing changed since the last build")
        return 0

    # Step 2b: own database.
    if target == "duckdb" and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others and not opts["replace"]:
            _err(f"factpull: {duckdb_path} holds objects Factpull did not create: {', '.join(others)}")
            _err(
                "factpull: keep your own tables and views in a separate database file that attaches "
                f"this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), or run "
                "factpull build --replace to drop them"
            )
            return 3
        if others:
            print(f"Replacing {len(others)} object(s) Factpull did not create: {', '.join(others)}")

    rl = _load("record-loader", repo_root)

    # Steps 3 to 5: tables.
    tables = []
    profiles = []
    table_model = None
    batches = []
    reserved = []
    if read_sources:
        tables, message = _read_tables(read_sources, repo_root)
        if tables is None:
            _err(f"factpull: {message}")
            return 3
        tp = _load("table-profiler", repo_root)
        used = set()
        for t in tables:
            p = tp.profile_table(t["name"], t["source_id"], t["columns"], t["rows"])
            name = _get(p, "name")
            candidate = name
            n = 1
            while candidate in used:
                n += 1
                candidate = tp.shorten_name(f"{name}_{n}")
            if candidate != name:
                _set(p, "name", candidate)
            used.add(candidate)
            profiles.append(p)
        rows_by_table = {_get(p, "name"): t["rows"] for p, t in zip(profiles, tables)}
        inclusions = tp.find_relationships(profiles, rows_by_table)
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(profiles, inclusions, repo_root=repo_root)
        entity_types = _get(table_model, "entity_types")
        reserved = [_get(et, "name") for et in entity_types]
        for et, p, t in zip(entity_types, profiles, tables):
            batches.append(_table_batch(rl, et, p, t))
    tables_arg = [
        {"source_id": t["source_id"], "entity": _get(p, "name"), "columns": t["columns"], "rows": t["rows"]}
        for p, t in zip(profiles, tables)
    ]
    model = table_model

    print(
        f"Read {len(tables)} table(s) from {len(read_sources)} source(s); "
        f"skipped {other} source(s) of other kinds"
    )

    # Step 5a: conversations.
    if conv_sources:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=cache_dir,
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=ledger_dir,
                now=now,
                tables=tables_arg,
                repo_root=repo_root,
            )
        except Exception as e:
            if not _is_llm_error(e):
                raise
            _err(f"factpull: model call failed ({getattr(e, 'category')}): {e}")
            return 1
        conv_model = _get(conv, "model")
        model = conv_model if model is None else _merge_model(model, conv_model)
        batches.extend(_get(conv, "batches"))
        rejected = _get(conv, "rejected")
        line = (
            f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} message(s) "
            f"from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, {rejected} rejected"
        )
        if rejected:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        open_text = f"{open_count} open"
        if open_count:
            open_text += " (" + ", ".join(f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        print(
            f"Discrepancies: {open_text}, {_get(ledger, 'accepted')} accepted, "
            f"{_get(ledger, 'resolved')} resolved"
        )
        for item in _get(conv, "skipped"):
            _err(f"factpull: skipped {item[0]}: {item[1]}")
    elif tables:
        # Step 5b: parties.
        pr = _load("party-resolver", repo_root)
        party = pr.resolve_parties([], [], tables_arg, model=None, cache_dir=cache_dir,
                                   reserved=reserved, repo_root=repo_root)
        if _get(party, "parties"):
            model = _merge_model(model, _get(party, "model"))
            batches.extend(_get(party, "batches"))

    # Project backup, before step 6.
    backup = None
    if os.path.exists(project_dir):
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, symlinks=True, dirs_exist_ok=True)
    try:
        return _deploy(
            repo_root, rl, sd, model, batches, sources, project_dir, target, duckdb_path,
            postgres_url, backup, state_path, build_path, ledger_dir, config_sha,
        )
    finally:
        if backup is not None and os.path.exists(backup):
            shutil.rmtree(backup)


def _deploy(repo_root, rl, sd, model, batches, sources, project_dir, target, duckdb_path,
            postgres_url, backup, state_path, build_path, ledger_dir, config_sha):
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    next_path = duckdb_path + ".next"
    if target == "duckdb":
        _remove(next_path)
        _remove(next_path + ".wal")
        db_path = next_path
    else:
        db_path = duckdb_path
    entity_types = _get(model, "entity_types")
    entity_names = [_get(et, "name") for et in entity_types]
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    stage = ["write"]
    emptied = [False]

    def fail(code):
        if target == "duckdb":
            _remove(next_path)
            _remove(next_path + ".wal")
            put_back = stage[0] in ("write", "compile", "plan", "apply", "load", "carry")
        else:
            put_back = stage[0] in ("write", "compile", "plan")
        if put_back:
            _put_back(project_dir, backup)
        if emptied[0]:
            _err(_EMPTY_NOTE)
        return code

    def dmt(args):
        return dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)

    # Step 6: project.
    try:
        dw.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
    except dw.WriteError as e:
        _err(f"factpull: {e}")
        return fail(3)
    print(f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} relationships -> {project_dir}")

    try:
        # Step 7: deploy.
        stage[0] = "compile"
        result = dmt(["compile"])
        if not _get(result, "ok"):
            _report("compile", result)
            return fail(1)
        stage[0] = "plan"
        result = dmt(["plan"])
        if target == "postgres":
            refused = _refused_tables(project_dir, result, entity_names)
            if refused:
                _remove(build_path)
                try:
                    names = rl.empty_tables(postgres_url, "public", refused, entity_names, repo_root=repo_root)
                except rl.LoadError as e:
                    _err(f"factpull: load failed: {e}")
                    return fail(1)
                if names:
                    print(f"Emptied {len(names)} table(s) to apply the new model: {', '.join(names)}")
                    emptied[0] = True
                result = dmt(["plan"])
        if not _get(result, "ok"):
            _report("plan", result)
            return fail(1)
        if target == "postgres":
            stage[0] = "room"
            needed, changed, dropped = _room(_read_plan(project_dir))
            if needed:
                _remove(build_path)
                try:
                    names = rl.empty_tables(postgres_url, "public", changed, entity_names + dropped,
                                            repo_root=repo_root)
                except rl.LoadError as e:
                    _err(f"factpull: load failed: {e}")
                    return fail(1)
                if names:
                    print(
                        f"Emptied {len(names)} table(s) whose rows may not fit the new model: "
                        f"{', '.join(names)}; they stay empty until a build succeeds"
                    )
                    emptied[0] = True
        stage[0] = "apply"
        result = dmt(["apply", "--allow-destructive"])
        if not _get(result, "ok"):
            _report("apply", result)
            return fail(1)

        # Step 8: load.
        stage[0] = "load"
        schema = "main" if target == "duckdb" else "public"
        try:
            counts = rl.load(target, db_path, postgres_url, schema, batches, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"factpull: load failed: {e}")
            return fail(1)
        emptied[0] = False
        for et in entity_types:
            name = _get(et, "name")
            print(f"Loaded {counts.get(name, 0)} rows into {name}")

        # Step 9: test.
        stage[0] = "test"
        test = dmt(["test"])
    except dr.DmtNotFound as e:
        _err(f"factpull: {e}")
        return fail(3)
    out = _get(test, "stdout")
    if out:
        print(out, end="" if out.endswith("\n") else "\n")

    # Step 9a: swap.
    if target == "duckdb":
        stage[0] = "carry"
        try:
            rl.carry_audit(duckdb_path, next_path, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"factpull: load failed: {e}")
            return fail(1)
        _remove(duckdb_path + ".wal")
        os.replace(next_path, duckdb_path)
        if os.path.exists(next_path + ".wal"):
            os.replace(next_path + ".wal", duckdb_path + ".wal")
        dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)

    if not _get(test, "ok"):
        print("Build finished with failing tests")
        _report("test", test)
        return 1

    # Step 10: state.
    sd.save_state(sources, state_path)
    info = {"config_sha256": config_sha, "factpull": _factpull_version(),
            "ledger_sha256": _ledger_hash(ledger_dir)}
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    print("Build complete")
    return 0
