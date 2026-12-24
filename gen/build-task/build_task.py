"""The `factpull build` verb."""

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

USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
EMPTY_MSG = "factpull: the tables are empty until the next successful build"
TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    folder = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(folder):
        folder = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(folder, name + ".py"))
    cached = sys.modules.get(name)
    cached_file = getattr(cached, "__file__", None)
    if cached_file and os.path.realpath(cached_file) == path:
        return cached
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _g(obj, dotted):
    for key in dotted.split("."):
        obj = _get(obj, key)
    return obj


# ---------------------------------------------------------------- helpers

class _BadArgument(Exception):
    pass


def _parse(args):
    workspace, force, replace = None, False, False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            force = True
        elif arg == "--replace":
            replace = True
        elif arg == "--workspace" and i + 1 < len(args):
            i += 1
            workspace = args[i]
        else:
            raise _BadArgument(arg)
        i += 1
    return workspace, force, replace


def _sha_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for fname in files:
            full = os.path.join(root, fname)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    entries.sort()
    digest = hashlib.sha256()
    for rel, full in entries:
        digest.update((rel + "\n" + _sha_file(full) + "\n").encode("utf-8"))
    return digest.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    keys = ("config_sha256", "factpull", "ledger_sha256")
    if isinstance(doc, dict) and all(isinstance(doc.get(k), str) for k in keys):
        return doc
    return None


def _up_to_date(sd, sources, workspace, config):
    fp_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build = _read_build(os.path.join(fp_dir, "build.json"))
    if build is None or not os.path.exists(state_path):
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    return (
        build["config_sha256"] == _sha_file(os.path.join(workspace, "factpull.toml"))
        and build["ledger_sha256"] == _ledger_hash(os.path.join(fp_dir, "ledger"))
        and build["factpull"] == _factpull_version()
        and (_g(config, "output.target") != "duckdb"
             or os.path.exists(_g(config, "output.duckdb_path")))
    )


def _known_tables(project_dir):
    import yaml

    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
    except (OSError, ValueError, yaml.YAMLError):
        return set()
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(entities, list):
        return set()
    return {(e.get("schema"), e.get("name")) for e in entities if isinstance(e, dict)}


_OBJECT_QUERIES = (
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


def _other_objects(duckdb_path, project_dir):
    import duckdb

    known = _known_tables(project_dir)
    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]
        for kind, sql in _OBJECT_QUERIES:
            for schema, name in con.execute(sql, [db]).fetchall():
                own = kind == "table" and (
                    (schema == "main" and (name == "factpull_provenance" or name.startswith("dmt_")))
                    or (schema, name) in known
                )
                if not own:
                    found.add(f"{schema}.{name} ({kind})")
        rows = con.execute(
            "SELECT schema_name FROM duckdb_schemas() WHERE NOT internal AND database_name = ?",
            [db],
        ).fetchall()
        for (schema,) in rows:
            if schema != "main":
                found.add(f"{schema} (schema)")
    finally:
        con.close()
    return sorted(found)


def _merge(base, extra):
    return type(base)(
        entity_types=list(_get(base, "entity_types")) + list(_get(extra, "entity_types")),
        relationships=list(_get(base, "relationships")) + list(_get(extra, "relationships")),
    )


def _remove(path):
    if os.path.lexists(path):
        os.remove(path)


def _put_back(project_dir, backup):
    shutil.rmtree(project_dir, ignore_errors=True)
    if backup is not None:
        os.replace(backup, project_dir)


def _read_plan(project_dir):
    try:
        with open(os.path.join(project_dir, "target", "plan.json"), encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, ValueError):
        return {}
    return plan if isinstance(plan, dict) else {}


def _refused_tables(project_dir, names):
    refusals = _read_plan(project_dir).get("refusals")
    if not isinstance(refusals, list) or not refusals:
        return []
    tables = []
    for item in refusals:
        key = str(item.get("relation_key"))
        table = key[len("public."):]
        if item.get("code") != "E501" or not key.startswith("public.") or table not in names:
            return []
        if table not in tables:
            tables.append(table)
    return tables


def _needs_room(step):
    kind = step.get("kind")
    details = [r.get("detail") or {} for r in step.get("reasons") or []]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _table_of(step):
    return step["relation_key"].split(".", 1)[1]


def _dmt_failed(cmd, res):
    print(f"factpull: dmt {cmd} failed (exit {_get(res, 'exit_code')})", file=sys.stderr)
    diagnostics = _get(res, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            print(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                  f"{_get(d, 'code')}: {_get(d, 'message')}", file=sys.stderr)
    else:
        lines = (_get(res, "stderr") or "").splitlines() + (_get(res, "stdout") or "").splitlines()
        for line in [ln for ln in lines if ln.strip()][-20:]:
            print("  " + line, file=sys.stderr)
    return 1


def _load_failed(exc):
    print(f"factpull: load failed: {exc}", file=sys.stderr)
    return 1


def _names_in(exc):
    return {cls.__name__ for cls in type(exc).__mro__}


# ---------------------------------------------------------------- main

def main(argv, *, repo_root="."):
    try:
        workspace_arg, force, replace = _parse(list(argv[1:]))
    except _BadArgument as exc:
        print(f"factpull: bad argument: {exc}; {USAGE}", file=sys.stderr)
        return 3

    cfg = _load("fp-config", repo_root)
    try:
        workspace = cfg.find_workspace(workspace_arg or os.getcwd())
        config = cfg.load_config(workspace)
    except cfg.ConfigError as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return 3

    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_g(config, "sources.paths"), _g(config, "sources.exclude"),
                              workspace, repo_root=repo_root)
    except sd.DiscoveryError as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return 3

    cp = _load("conversation-pipeline", repo_root)
    table_sources, conv_sources, skipped = [], [], 0
    for source in sources:
        kind = _get(source, "kind")
        if kind == "table":
            table_sources.append(source)
        elif cp.is_conversation_source(source):
            conv_sources.append(source)
        elif kind == "tree" and os.path.splitext(_get(source, "path"))[1].lower() in TREE_EXTS:
            table_sources.append(source)
        elif kind == "log":
            table_sources.append(source)
        else:
            skipped += 1

    if not table_sources and not conv_sources:
        print("factpull: no table or conversation sources found", file=sys.stderr)
        return 1

    if not force and _up_to_date(sd, sources, workspace, config):
        print("Nothing changed since the last build")
        return 0

    target = _g(config, "output.target")
    duckdb_path = _g(config, "output.duckdb_path")
    project_dir = _g(config, "output.project_dir")
    if target == "duckdb" and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others and not replace:
            print(f"factpull: {duckdb_path} holds objects Factpull did not create: "
                  f"{', '.join(others)}", file=sys.stderr)
            print(f"factpull: keep your own tables and views in a separate database file "
                  f"that attaches this one read-only, ATTACH '{duckdb_path}' AS factpull "
                  f"(READ_ONLY), or run factpull build --replace to drop them", file=sys.stderr)
            return 3
        if others:
            print(f"Replacing {len(others)} object(s) Factpull did not create: {', '.join(others)}")

    fp_dir = os.path.join(workspace, ".factpull")
    cache_dir = os.path.join(fp_dir, "llm")

    ti = _load("table-ingest", repo_root)
    tset = None
    tmodel = None
    tables = []
    table_names = []
    if table_sources:
        try:
            tset = ti.read_tables(table_sources, repo_root=repo_root)
        except ti.READ_ERRORS as exc:
            print(f"factpull: {exc}", file=sys.stderr)
            return 3
        tm = _load("table-modeler", repo_root)
        tmodel = tm.build_model(_get(tset, "profiles"), _get(tset, "inclusions"),
                                repo_root=repo_root)
        tables = list(_get(tset, "tables"))
        table_names = [_get(e, "name") for e in _get(tmodel, "entity_types")]

    model = tmodel
    extra_batches = []
    conv = None
    if conv_sources:
        provider = _g(config, "model.provider")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if provider == "none" else _g(config, "model.extract_model"),
                cache_dir=cache_dir,
                max_chars=_g(config, "extract.chunk_chars"),
                min_confidence=_g(config, "extract.min_confidence"),
                reserved=list(table_names),
                passes=_g(config, "extract.passes"),
                ledger_dir=os.path.join(fp_dir, "ledger"),
                now=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                tables=tables,
                repo_root=repo_root,
            )
        except Exception as exc:
            names = _names_in(exc)
            if "LlmError" in names:
                print(f"factpull: model call failed ({getattr(exc, 'category')}): {exc}",
                      file=sys.stderr)
                return 1
            if names & {"LedgerError", "RegistryError"}:
                print(f"factpull: {exc}", file=sys.stderr)
                return 3
            raise
        conv_model = _get(conv, "model")
        model = conv_model if model is None else _merge(model, conv_model)
        extra_batches = list(_get(conv, "batches"))
    elif tables:
        pr = _load("party-resolver", repo_root)
        parties = pr.resolve_parties([], [], tables, model=None, cache_dir=cache_dir,
                                     reserved=list(table_names), repo_root=repo_root)
        if _get(parties, "parties"):
            model = _merge(model, _get(parties, "model"))
            extra_batches = list(_get(parties, "batches"))

    print(f"Read {len(tables)} table(s) from {len(table_sources)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    replaced = list(_get(tset, "replaced")) if tset is not None else []
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for source_id, message in _get(conv, "skipped"):
            print(f"factpull: skipped {source_id}: {message}", file=sys.stderr)
        replaced += list(_get(conv, "replaced"))
    for source_id, count, location in replaced:
        tail = "" if location is None else f", first at {location}"
        print(f"factpull: replaced {count} character(s) that are not valid text in "
              f"{source_id}{tail}", file=sys.stderr)

    backup = None
    if os.path.exists(project_dir):
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, dirs_exist_ok=True)
    try:
        return _deploy(
            repo_root=repo_root, config=config, workspace=workspace, sources=sources,
            model=model, tmodel=tmodel, tset=tset, extra_batches=extra_batches,
            backup=backup, ti=ti, sd=sd,
        )
    finally:
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)


def _deploy(*, repo_root, config, workspace, sources, model, tmodel, tset, extra_batches,
            backup, ti, sd):
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    target = _g(config, "output.target")
    duckdb_path = _g(config, "output.duckdb_path")
    project_dir = _g(config, "output.project_dir")
    pg_url = _g(config, "output.postgres_url")
    fp_dir = os.path.join(workspace, ".factpull")
    build_json = os.path.join(fp_dir, "build.json")
    is_duck = target == "duckdb"
    next_path = duckdb_path + ".next"
    nexts = [next_path, next_path + ".wal"] if is_duck else []
    for path in nexts:
        _remove(path)
    db_path = next_path if is_duck else duckdb_path

    entity_types = list(_get(model, "entity_types"))
    names = [_get(e, "name") for e in entity_types]
    state = {"restore": True, "emptied": False}

    def fail(code):
        if state["restore"]:
            _put_back(project_dir, backup)
            for path in nexts:
                _remove(path)
        if state["emptied"]:
            print(EMPTY_MSG, file=sys.stderr)
        return code

    # Step 6
    try:
        dw.write_project(model, project_dir, target, db_path, pg_url, repo_root=repo_root)
    except dw.WriteError as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return fail(3)
    print(f"Model: {len(entity_types)} entities, "
          f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(pg_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}

    def run(args):
        return dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)

    try:
        # Step 7
        res = run(["compile"])
        if not _get(res, "ok"):
            return fail(_dmt_failed("compile", res))
        res = run(["plan"])
        if not _get(res, "ok") and not is_duck and _get(res, "exit_code") == 2:
            refused = _refused_tables(project_dir, names)
            if refused:
                _remove(build_json)
                try:
                    emptied = rl.empty_tables(pg_url, "public", refused, names,
                                              repo_root=repo_root)
                except rl.LoadError as exc:
                    return fail(_load_failed(exc))
                if emptied:
                    print(f"Emptied {len(emptied)} table(s) to apply the new model: "
                          f"{', '.join(emptied)}")
                    state["emptied"] = True
                res = run(["plan"])
        if not _get(res, "ok"):
            return fail(_dmt_failed("plan", res))

        if not is_duck:
            plan = _read_plan(project_dir)
            steps = plan.get("steps") if isinstance(plan.get("steps"), list) else []
            changed = []
            for step in steps:
                if _needs_room(step) and _table_of(step) not in changed:
                    changed.append(_table_of(step))
            if changed:
                _remove(build_json)
                drops = [_table_of(s) for s in steps if s.get("kind") == "drop_table"]
                try:
                    emptied = rl.empty_tables(pg_url, "public", changed, names + drops,
                                              repo_root=repo_root)
                except rl.LoadError as exc:
                    return fail(_load_failed(exc))
                if emptied:
                    print(f"Emptied {len(emptied)} table(s) whose rows may not fit the new "
                          f"model: {', '.join(emptied)}; they stay empty until a build succeeds")
                    state["emptied"] = True
            state["restore"] = False

        res = run(["apply", "--allow-destructive"])
        if not _get(res, "ok"):
            return fail(_dmt_failed("apply", res))

        # Step 8
        batches = []
        if tset is not None:
            batches = list(ti.table_batches(list(_get(tmodel, "entity_types")), tset,
                                            repo_root=repo_root))
        batches += extra_batches
        try:
            counts = rl.load(target, db_path, pg_url, "main" if is_duck else "public",
                             batches, repo_root=repo_root)
        except rl.LoadError as exc:
            return fail(_load_failed(exc))
        state["restore"] = False
        state["emptied"] = False
        for name in names:
            print(f"Loaded {_get(counts, name)} rows into {name}")

        # Step 9
        test = run(["test"])
    except dr.DmtNotFound as exc:
        print(f"factpull: {exc}", file=sys.stderr)
        return fail(3)
    sys.stdout.write(_get(test, "stdout") or "")

    # Step 9a
    if is_duck:
        try:
            rl.carry_audit(duckdb_path, next_path, repo_root=repo_root)
        except rl.LoadError as exc:
            state["restore"] = True
            return fail(_load_failed(exc))
        _remove(duckdb_path + ".wal")
        os.replace(next_path, duckdb_path)
        if os.path.exists(next_path + ".wal"):
            os.replace(next_path + ".wal", duckdb_path + ".wal")
        dw.write_project(model, project_dir, target, duckdb_path, pg_url, repo_root=repo_root)

    if not _get(test, "ok"):
        print("Build finished with failing tests")
        return _dmt_failed("test", test)
    print("Build complete")

    # Step 10
    sd.save_state(sources, os.path.join(fp_dir, "state.json"))
    doc = {
        "config_sha256": _sha_file(os.path.join(workspace, "factpull.toml")),
        "factpull": _factpull_version(),
        "ledger_sha256": _ledger_hash(os.path.join(fp_dir, "ledger")),
    }
    with open(build_json, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    return 0
