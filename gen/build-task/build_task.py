"""The ``factpull build`` verb.

Reads every table, JSON, XML and log source of a workspace, builds the
model, writes it as a dmt project, has dmt compile, plan and apply it,
loads the rows and their provenance, and has dmt test them. Conversations
and documents go through the conversation pipeline.
"""

import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import urllib.parse

DMT_ENV = "FACTPULL_DMT"

_EMPTY = "factpull: the tables are empty until the next successful build"
_USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")

_DEPS = {
    "loader": "record-loader",
    "cfg": "fp-config",
    "disc": "source-discovery",
    "conv": "conversation-pipeline",
    "tab": "tabular-reader",
    "tree": "tree-reader",
    "log": "log-reader",
    "flat": "tree-flattener",
    "prof": "table-profiler",
    "modeler": "table-modeler",
    "party": "party-resolver",
    "writer": "dmt-writer",
    "runner": "dmt-runner",
}

_CATALOG = (
    ("table", "SELECT schema_name, table_name FROM duckdb_tables() "
              "WHERE NOT internal AND database_name = ?"),
    ("view", "SELECT schema_name, view_name FROM duckdb_views() "
             "WHERE NOT internal AND database_name = ?"),
    ("sequence", "SELECT schema_name, sequence_name FROM duckdb_sequences() "
                 "WHERE database_name = ?"),
    ("macro", "SELECT schema_name, function_name FROM duckdb_functions() "
              "WHERE NOT internal AND function_type IN ('macro', 'table_macro') "
              "AND database_name = ?"),
    ("index", "SELECT schema_name, index_name FROM duckdb_indexes() "
              "WHERE database_name = ?"),
    ("type", "SELECT schema_name, type_name FROM duckdb_types() "
             "WHERE NOT internal AND database_name = ?"),
)
_SCHEMAS = ("SELECT schema_name FROM duckdb_schemas() "
            "WHERE NOT internal AND database_name = ? AND schema_name <> 'main'")


class _Usage(Exception):
    pass


class _DmtFailed(Exception):
    def __init__(self, cmd, result):
        super().__init__(cmd)
        self.cmd = cmd
        self.result = result


# --- dependency loading -------------------------------------------------

def _tool_root():
    folder = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(folder) != "gen" and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    return os.path.dirname(folder)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    folder = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(folder):
        folder = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(folder, name + ".py"))
    module = sys.modules.get(name)
    if module is not None and os.path.realpath(getattr(module, "__file__", None) or "") == path:
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _put(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


# --- small helpers ------------------------------------------------------

def _err(text):
    print(text, file=sys.stderr)


def _read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for name in files:
            path = os.path.join(root, name)
            entries.append((os.path.relpath(path, ledger_dir).replace(os.sep, "/"), path))
    digest = hashlib.sha256()
    for rel, path in sorted(entries):
        digest.update((rel + "\n").encode("utf-8"))
        digest.update((hashlib.sha256(_read_bytes(path)).hexdigest() + "\n").encode("utf-8"))
    return digest.hexdigest()


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _counts(mapping):
    return ", ".join(f"{key} {value}" for key, value in mapping.items())


def _parse(argv):
    if list(argv[:1]) != ["build"]:
        raise _Usage(_USAGE)
    opts = {"workspace": None, "force": False, "replace": False}
    rest = list(argv[1:])
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in ("--force", "--replace"):
            opts[arg[2:]] = True
        elif arg == "--workspace" and i + 1 < len(rest):
            opts["workspace"] = rest[i + 1]
            i += 1
        else:
            raise _Usage(f"bad argument: {arg}; {_USAGE}")
        i += 1
    return opts


# --- step 2a and 2b -----------------------------------------------------

def _up_to_date(m, sources, state_path, build_path, want, target, duckdb_path):
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    scan = m.disc.compare(sources, state_path)
    if _g(scan, "new") or _g(scan, "changed") or _g(scan, "removed"):
        return False
    try:
        data = json.loads(_read_bytes(build_path))
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    return (all(data.get(key) == value for key, value in want.items())
            and (target != "duckdb" or os.path.exists(duckdb_path)))


def _model_tables(project_dir):
    import yaml

    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
        return {(entity["schema"], entity["name"]) for entity in doc["entities"]}
    except Exception:
        return set()


def _other_objects(duckdb_path, project_dir):
    import duckdb

    own = _model_tables(project_dir) | {("main", "factpull_provenance")}
    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        database = con.execute("SELECT current_database()").fetchone()[0]
        for kind, sql in _CATALOG:
            for schema, name in con.execute(sql, [database]).fetchall():
                if kind == "table" and ((schema, name) in own
                                        or (schema == "main" and name.startswith("dmt_"))):
                    continue
                found.add(f"{schema}.{name} ({kind})")
        for (schema,) in con.execute(_SCHEMAS, [database]).fetchall():
            found.add(f"{schema} (schema)")
    finally:
        con.close()
    return sorted(found)


# --- step 3: reading tables ---------------------------------------------

class _Read:
    __slots__ = ("name", "columns", "rows", "source_id", "where")

    def __init__(self, table, source_id, where):
        self.name = _g(table, "name")
        self.columns = list(_g(table, "columns"))
        self.rows = _g(table, "rows")
        self.source_id = source_id
        self.where = where


def _delimited(table, source_id):
    lines = _g(table, "lines")
    columns = list(_g(table, "columns"))
    return _Read(table, source_id,
                 lambda i, c, cell: (f"line {lines[i]}, column {columns[c]}", cell))


def _sheet(table, source_id, sheet):
    lines = _g(table, "lines")
    columns = list(_g(table, "columns"))
    return _Read(table, source_id,
                 lambda i, c, cell: (f"row {lines[i]}, column {columns[c]} of sheet {sheet}", cell))


def _pointer(pointer):
    return f"pointer {pointer}" if pointer else "document root"


def _flat(table, source_id):
    pointers = _g(table, "pointers")
    return _Read(table, source_id, lambda i, c, cell: (_pointer(pointers[i][c]), cell))


def _logged(table, source_id, written):
    columns = list(_g(table, "columns"))
    rows = _g(table, "rows")
    at = columns.index("log_line")
    return _Read(table, source_id,
                 lambda i, c, cell: (f"line {rows[i][at]}, field {columns[c]}",
                                     written[i].get(columns[c], cell)))


def _read_sources(m, sources):
    reads = []
    for source in sorted(sources, key=lambda s: _g(s, "source_id")):
        path = _g(source, "path")
        source_id = _g(source, "source_id")
        kind = _g(source, "kind")
        stem, ext = os.path.splitext(os.path.basename(path))
        if kind == "table" and ext.lower() == ".xlsx":
            for sheet in m.tab.list_sheets(path):
                reads.append(_sheet(m.tab.read_table(path, sheet), source_id, sheet))
        elif kind == "table":
            reads.append(_delimited(m.tab.read_table(path), source_id))
        elif kind == "tree":
            reads.extend(_flat(t, source_id) for t in m.flat.flatten(m.tree.read_tree(path), stem))
        else:
            log = m.log.read_log(path)
            written = _g(log, "written")
            flats = m.flat.flatten(_g(log, "records"), stem)
            reads.extend(_logged(t, source_id, written) if n == 0 else _flat(t, source_id)
                         for n, t in enumerate(flats))
    return reads


# --- rows and provenance ------------------------------------------------

def _provenance(row_class, entity, columns, keys, offset, rows, read):
    for i, (row, cells) in enumerate(zip(rows, read.rows)):
        entity_key = "|".join(row[k] for k in keys)
        for c, cell in enumerate(cells):
            if cell is not None:
                location, quote = read.where(i, c, cell)
                yield row_class(entity=entity, entity_key=entity_key, field=columns[c + offset],
                                source_id=read.source_id, location=location, quote=quote,
                                confidence=1.0)


def _batch(m, entity_type, profile, read):
    fields = list(_g(entity_type, "fields"))
    columns = [_g(f, "name") for f in fields]
    types_ = [_g(f, "type") for f in fields]
    if _g(profile, "primary_key"):
        rows = read.rows
    else:
        rows = [[str(n)] + list(row) for n, row in enumerate(read.rows, 1)]
    offset = len(columns) - len(read.columns)
    keys = [columns.index(k) for k in _g(entity_type, "primary_key")]
    name = _g(entity_type, "name")
    return m.loader.RowBatch(
        entity=name, columns=columns, types=types_, rows=rows,
        provenance=_provenance(m.loader.ProvenanceRow, name, columns, keys, offset, rows, read))


def _extend(base, extra):
    if base is None:
        return extra
    _put(base, "entity_types", list(_g(base, "entity_types")) + list(_g(extra, "entity_types")))
    _put(base, "relationships", list(_g(base, "relationships")) + list(_g(extra, "relationships")))
    return base


# --- plan reading -------------------------------------------------------

def _read_plan(project_dir):
    try:
        plan = json.loads(_read_bytes(os.path.join(project_dir, "target", "plan.json")))
    except (OSError, ValueError):
        return {}
    return plan if isinstance(plan, dict) else {}


def _refused(project_dir, names):
    refusals = _read_plan(project_dir).get("refusals")
    refusals = refusals if isinstance(refusals, list) else []
    tables = {"public." + name: name for name in names}
    out = []
    for item in refusals:
        if not (isinstance(item, dict) and item.get("code") == "E501"
                and item.get("relation_key") in tables):
            return []
        table = tables[item["relation_key"]]
        if table not in out:
            out.append(table)
    return out


def _needs_room(step):
    kind = step.get("kind")
    details = [reason.get("detail") or {} for reason in step.get("reasons") or []]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _room(plan, names):
    steps = plan.get("steps")
    steps = steps if isinstance(steps, list) else []
    changed, dropped = [], []
    for step in steps:
        table = str(step.get("relation_key")).split(".", 1)[-1]
        if _needs_room(step) and table not in changed:
            changed.append(table)
        if step.get("kind") == "drop_table":
            dropped.append(table)
    return changed, list(names) + dropped


# --- project on failure -------------------------------------------------

def _backup(project_dir):
    if not os.path.exists(project_dir):
        return None
    backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
    shutil.copytree(project_dir, os.path.join(backup, "project"))
    return backup


def _put_back(project_dir, backup):
    shutil.rmtree(project_dir, ignore_errors=True)
    if backup:
        os.replace(os.path.join(backup, "project"), project_dir)


def _report(failure):
    result = failure.result
    _err(f"factpull: dmt {failure.cmd} failed (exit {_g(result, 'exit_code')})")
    diagnostics = list(_g(result, "diagnostics"))
    for d in diagnostics:
        _err(f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} {_g(d, 'code')}: {_g(d, 'message')}")
    if not diagnostics:
        text = _g(result, "stderr").splitlines() + _g(result, "stdout").splitlines()
        for line in [line for line in text if line.strip()][-20:]:
            _err("  " + line)


# --- the build ----------------------------------------------------------

def main(argv, *, repo_root="."):
    m = types.SimpleNamespace(**{key: _load(slug, repo_root) for key, slug in _DEPS.items()})
    ctx = {"emptied": False}
    usage = (_Usage, m.cfg.ConfigError, m.disc.DiscoveryError, m.tab.TableReadError,
             m.tree.TreeReadError, m.log.LogReadError, m.runner.DmtNotFound)
    try:
        return _build(list(argv), repo_root, m, ctx)
    except _DmtFailed as failure:
        _report(failure)
        code = 1
    except m.loader.LoadError as error:
        _err(f"factpull: load failed: {error}")
        code = 1
    except usage as error:
        _err(f"factpull: {error}")
        code = 3
    except Exception as error:
        if type(error).__name__ != "LlmError":
            raise
        _err(f"factpull: model call failed ({error.category}): {error}")
        return 1
    if ctx["emptied"]:
        _err(_EMPTY)
    return code


def _build(argv, repo_root, m, ctx):
    opts = _parse(argv)
    workspace = m.cfg.find_workspace(opts["workspace"] or os.getcwd())
    config = m.cfg.load_config(workspace)
    src_cfg = _g(config, "sources")
    out_cfg = _g(config, "output")
    model_cfg = _g(config, "model")
    extract_cfg = _g(config, "extract")
    target = _g(out_cfg, "target")
    project_dir = _g(out_cfg, "project_dir")
    duckdb_path = _g(out_cfg, "duckdb_path")
    postgres_url = _g(out_cfg, "postgres_url")
    run_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    ledger_dir = os.path.join(run_dir, "ledger")

    # Step 2: sources.
    sources = m.disc.discover(_g(src_cfg, "paths"), _g(src_cfg, "exclude"), workspace,
                              repo_root=repo_root)
    readable, convs, skipped = [], [], 0
    for source in sources:
        kind = _g(source, "kind")
        if kind == "table":
            readable.append(source)
        elif m.conv.is_conversation_source(source):
            convs.append(source)
        elif kind == "log" or (kind == "tree"
                               and os.path.splitext(_g(source, "path"))[1].lower() in _TREE_EXTS):
            readable.append(source)
        else:
            skipped += 1
    if not readable and not convs:
        _err("factpull: no table or conversation sources found")
        return 1

    # Step 2a: up to date.
    config_sha = hashlib.sha256(_read_bytes(os.path.join(workspace, "factpull.toml"))).hexdigest()
    version = _version()
    want = {"config_sha256": config_sha, "ledger_sha256": _ledger_hash(ledger_dir),
            "factpull": version}
    if not opts["force"] and _up_to_date(m, sources, state_path, build_path, want, target,
                                         duckdb_path):
        print("Nothing changed since the last build")
        return 0

    # Step 2b: own database.
    duck = target == "duckdb"
    if duck and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others:
            listing = ", ".join(others)
            if not opts["replace"]:
                _err(f"factpull: {duckdb_path} holds objects Factpull did not create: {listing}")
                _err("factpull: keep your own tables and views in a separate database file that "
                     f"attaches this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), "
                     "or run factpull build --replace to drop them")
                return 3
            print(f"Replacing {len(others)} object(s) Factpull did not create: {listing}")

    # Steps 3 and 4: tables and profiles.
    reads = _read_sources(m, readable)
    profiles, tables_arg, seen = [], [], set()
    for read in reads:
        profile = m.prof.profile_table(read.name, read.source_id, read.columns, read.rows)
        base = _g(profile, "name")
        name, n = base, 2
        while name in seen:
            name = m.prof.shorten_name(f"{base}_{n}")
            n += 1
        _put(profile, "name", name)
        seen.add(name)
        profiles.append(profile)
        tables_arg.append({"source_id": read.source_id, "entity": name,
                           "columns": read.columns, "rows": read.rows})

    # Step 5: model.
    model, reserved, batches = None, [], []
    if readable:
        inclusions = m.prof.find_relationships(
            profiles, {_g(p, "name"): r.rows for p, r in zip(profiles, reads)})
        model = m.modeler.build_model(profiles, inclusions, repo_root=repo_root)
        entity_types = list(_g(model, "entity_types"))
        reserved = [_g(e, "name") for e in entity_types]
        batches = [_batch(m, e, p, r) for e, p, r in zip(entity_types, profiles, reads)]

    llm_model = None if _g(model_cfg, "provider") == "none" else _g(model_cfg, "extract_model")
    cache_dir = os.path.join(run_dir, "llm")

    # Step 5a: conversations.
    conv = None
    if convs:
        conv = m.conv.build_conversations(
            convs, model=llm_model, cache_dir=cache_dir,
            max_chars=_g(extract_cfg, "chunk_chars"),
            min_confidence=_g(extract_cfg, "min_confidence"), reserved=reserved,
            passes=_g(extract_cfg, "passes"), ledger_dir=ledger_dir, now=_now(),
            tables=tables_arg, repo_root=repo_root)
        model = _extend(model, _g(conv, "model"))
        batches = batches + list(_g(conv, "batches"))

    print(f"Read {len(reads)} table(s) from {len(readable)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _g(conv, "rejected")
        line = (f"Read {_g(conv, 'conversations')} conversation(s) with {_g(conv, 'messages')} "
                f"message(s) from {_g(conv, 'sources')} source(s); {_g(conv, 'facts')} fact(s) "
                f"kept, {rejected} rejected")
        if rejected:
            line += f" ({_counts(_g(conv, 'rejected_by_reason'))})"
        print(line)
        ledger = _g(conv, "ledger")
        opened = _g(ledger, "open")
        detail = f" ({_counts(_g(ledger, 'open_by_kind'))})" if opened else ""
        print(f"Discrepancies: {opened} open{detail}, {_g(ledger, 'accepted')} accepted, "
              f"{_g(ledger, 'resolved')} resolved")
        for source_id, message in _g(conv, "skipped"):
            _err(f"factpull: skipped {source_id}: {message}")
    elif reads:
        # Step 5b: parties.
        parties = m.party.resolve_parties([], [], tables_arg, model=llm_model,
                                          cache_dir=cache_dir, reserved=reserved,
                                          repo_root=repo_root)
        if _g(parties, "parties"):
            model = _extend(model, _g(parties, "model"))
            batches = batches + list(_g(parties, "batches"))

    # Steps 6 to 10.
    nxt = duckdb_path + ".next"
    db_path = nxt if duck else duckdb_path
    schema = "main" if duck else "public"
    backup = _backup(project_dir)
    guard = {"on": True}
    try:
        return _deploy(m, repo_root, ctx, guard, model, batches, sources, target, duck,
                       project_dir, duckdb_path, nxt, db_path, schema, postgres_url,
                       state_path, build_path, ledger_dir, config_sha, version)
    except BaseException:
        if guard["on"]:
            _remove(nxt)
            _remove(nxt + ".wal")
            _put_back(project_dir, backup)
        raise
    finally:
        if backup:
            shutil.rmtree(backup, ignore_errors=True)


def _deploy(m, repo_root, ctx, guard, model, batches, sources, target, duck, project_dir,
            duckdb_path, nxt, db_path, schema, postgres_url, state_path, build_path,
            ledger_dir, config_sha, version):
    # Step 6: project.
    _remove(nxt)
    _remove(nxt + ".wal")
    m.writer.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
    entity_types = list(_g(model, "entity_types"))
    names = [_g(e, "name") for e in entity_types]
    print(f"Model: {len(entity_types)} entities, {len(_g(model, 'relationships'))} "
          f"relationships -> {project_dir}")

    # Step 7: deploy.
    command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.urlsplit(postgres_url).password
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password or "")}

    def run(args):
        return m.runner.run_dmt(project_dir, args, dmt_command=command, env=env)

    def check(args, result):
        if not _g(result, "ok"):
            raise _DmtFailed(args[0], result)

    check(["compile"], run(["compile"]))
    plan = run(["plan"])
    if not duck and _g(plan, "exit_code") == 2:
        refused = _refused(project_dir, names)
        if refused:
            # Step 7r: replan once after emptying the refused tables.
            _remove(build_path)
            emptied = m.loader.empty_tables(postgres_url, "public", refused, names,
                                            repo_root=repo_root)
            if emptied:
                print(f"Emptied {len(emptied)} table(s) to apply the new model: "
                      f"{', '.join(emptied)}")
                ctx["emptied"] = True
            plan = run(["plan"])
    check(["plan"], plan)

    if not duck:
        # Step 7a: make room.
        changed, tables = _room(_read_plan(project_dir), names)
        if changed:
            _remove(build_path)
            emptied = m.loader.empty_tables(postgres_url, "public", changed, tables,
                                            repo_root=repo_root)
            if emptied:
                print(f"Emptied {len(emptied)} table(s) whose rows may not fit the new model: "
                      f"{', '.join(emptied)}; they stay empty until a build succeeds")
                ctx["emptied"] = True

    apply = run(["apply", "--allow-destructive"])
    guard["on"] = duck
    check(["apply"], apply)

    # Step 8: load.
    counts = m.loader.load(target, db_path, postgres_url, schema, batches, repo_root=repo_root)
    for name in names:
        print(f"Loaded {_g(counts, name)} rows into {name}")

    # Step 9: test.
    test = run(["test"])
    sys.stdout.write(_g(test, "stdout"))

    # Step 9a: swap.
    if duck:
        m.loader.carry_audit(duckdb_path, nxt, repo_root=repo_root)
        guard["on"] = False
        _remove(duckdb_path + ".wal")
        os.replace(nxt, duckdb_path)
        if os.path.exists(nxt + ".wal"):
            os.replace(nxt + ".wal", duckdb_path + ".wal")
        m.writer.write_project(model, project_dir, target, duckdb_path, postgres_url,
                               repo_root=repo_root)

    if not _g(test, "ok"):
        print("Build finished with failing tests")
        raise _DmtFailed("test", test)

    # Step 10: state.
    m.disc.save_state(sources, state_path)
    info = {"config_sha256": config_sha, "factpull": version,
            "ledger_sha256": _ledger_hash(ledger_dir)}
    with open(build_path, "wb") as handle:
        handle.write((json.dumps(info, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print("Build complete")
    return 0
