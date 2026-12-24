"""The ``factpull build`` verb."""

import dataclasses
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

_USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
_EMPTY_NOTE = "factpull: the tables are empty until the next successful build"
_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")


# ---------------------------------------------------------------- helpers


class _Fail(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Ctx:
    def __init__(self):
        self.llm = None
        self.restore = False
        self.emptied = False
        self.backup = None
        self.next = None
        self.project_dir = None


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _g(obj, *keys):
    for key in keys:
        obj = _get(obj, key)
    return obj


def _err(msg):
    print(msg, file=sys.stderr)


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
    path = os.path.realpath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) \
            and os.path.realpath(existing.__file__) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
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


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_json(path):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read())
    except (OSError, ValueError):
        return None


def _read_build(path):
    data = _read_json(path)
    keys = ("config_sha256", "factpull", "ledger_sha256")
    if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in keys):
        return data
    return None


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


def _remove_db(path):
    _remove(path)
    _remove(path + ".wal")


def _parse(args):
    opts = {"workspace": None, "force": False, "replace": False}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--workspace" and i + 1 < len(args):
            opts["workspace"] = args[i + 1]
            i += 2
            continue
        if a == "--force":
            opts["force"] = True
        elif a == "--replace":
            opts["replace"] = True
        else:
            _err(f"factpull: bad argument: {a}; {_USAGE}")
            raise _Fail(3)
        i += 1
    return opts


def _other_objects(duckdb_path, project_dir):
    import duckdb
    import yaml

    own = set()
    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), "r", encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        doc = None
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if isinstance(entities, list):
        for entry in entities:
            if isinstance(entry, dict):
                own.add((entry.get("schema"), entry.get("name")))
    own.add(("main", "factpull_provenance"))

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]

        def q(sql):
            return con.execute(sql, [db]).fetchall()

        found = set()
        for s, n in q("SELECT schema_name, table_name FROM duckdb_tables() "
                      "WHERE NOT internal AND database_name = ?"):
            if (s, n) in own or (s == "main" and n.startswith("dmt_")):
                continue
            found.add(f"{s}.{n} (table)")
        for s, n in q("SELECT schema_name, view_name FROM duckdb_views() "
                      "WHERE NOT internal AND database_name = ?"):
            found.add(f"{s}.{n} (view)")
        for s, n in q("SELECT schema_name, sequence_name FROM duckdb_sequences() "
                      "WHERE database_name = ?"):
            found.add(f"{s}.{n} (sequence)")
        for s, n in q("SELECT schema_name, function_name FROM duckdb_functions() "
                      "WHERE NOT internal AND function_type IN ('macro', 'table_macro') "
                      "AND database_name = ?"):
            found.add(f"{s}.{n} (macro)")
        for s, n in q("SELECT schema_name, index_name FROM duckdb_indexes() "
                      "WHERE database_name = ?"):
            found.add(f"{s}.{n} (index)")
        for s, n in q("SELECT schema_name, type_name FROM duckdb_types() "
                      "WHERE NOT internal AND database_name = ?"):
            found.add(f"{s}.{n} (type)")
        for (s,) in q("SELECT schema_name FROM duckdb_schemas() "
                      "WHERE NOT internal AND database_name = ?"):
            if s != "main":
                found.add(f"{s} (schema)")
    finally:
        con.close()
    return sorted(found)


def _combine(parts):
    if len(parts) == 1:
        return parts[0]
    ets = [et for p in parts for et in _get(p, "entity_types")]
    rels = [r for p in parts for r in _get(p, "relationships")]
    base = parts[0]
    if isinstance(base, dict):
        return {**base, "entity_types": ets, "relationships": rels}
    return dataclasses.replace(base, entity_types=ets, relationships=rels)


def _report(result, cmd):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    diags = _get(result, "diagnostics")
    if diags:
        for d in diags:
            _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                 f"{_get(d, 'code')}: {_get(d, 'message')}")
    else:
        text = _get(result, "stderr") + "\n" + _get(result, "stdout")
        lines = [line for line in text.splitlines() if line.strip()]
        for line in lines[-20:]:
            _err("  " + line)


def _refused(plan_path, names):
    plan = _read_json(plan_path)
    refusals = plan.get("refusals") if isinstance(plan, dict) else None
    if not isinstance(refusals, list) or not refusals:
        return []
    keys = {"public." + n for n in names}
    out = []
    for item in refusals:
        if not (isinstance(item, dict) and item.get("code") == "E501"
                and item.get("relation_key") in keys):
            return []
        table = item["relation_key"][len("public."):]
        if table not in out:
            out.append(table)
    return out


def _needs_room(step):
    kind = step.get("kind")
    details = [r["detail"] for r in step.get("reasons", [])]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _room(plan_path):
    plan = _read_json(plan_path)
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return [], []
    changed, drops = [], []
    for step in steps:
        table = (step.get("relation_key") or "").split(".", 1)[-1]
        if step.get("kind") == "drop_table":
            drops.append(table)
        elif _needs_room(step) and table not in changed:
            changed.append(table)
    return changed, drops


def _usage(ctx):
    llm = ctx.llm
    if llm is None:
        return
    ctx.llm = None
    t = llm.usage_totals()
    calls = int(_get(t, "calls"))
    cached = int(_get(t, "cached"))
    if calls + cached == 0:
        return
    unrecorded = int(_get(t, "unrecorded"))
    line = (f"Model usage: {calls} call(s), {cached} from the cache; "
            f"input {int(_get(t, 'uncached'))} uncached, {int(_get(t, 'cache_write'))} cache write, "
            f"{int(_get(t, 'cache_read'))} cache read; output {int(_get(t, 'output'))}")
    if cached:
        line += (f" (partial: {cached} repl(ies) came from the cache, "
                 f"and what they cost when first made is not counted)")
    if unrecorded:
        line += f" (partial: {unrecorded} call(s) reported no usage)"
    print(line)


def _put_back(ctx):
    if ctx.next is not None:
        _remove_db(ctx.next)
    shutil.rmtree(ctx.project_dir, ignore_errors=True)
    if ctx.backup is not None:
        os.replace(ctx.backup, ctx.project_dir)
        ctx.backup = None


# ---------------------------------------------------------------- build


def _build(argv, repo_root, ctx):
    opts = _parse(argv[1:])

    # 1. Workspace
    fc = _load("fp-config", repo_root)
    try:
        workspace = fc.find_workspace(opts["workspace"] or os.getcwd())
        config = fc.load_config(workspace)
    except fc.ConfigError as e:
        _err(f"factpull: {e}")
        raise _Fail(3)
    ws = _get(config, "workspace")
    output = _get(config, "output")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    project_dir = _get(output, "project_dir")
    pg_url = _get(output, "postgres_url")
    fpdir = os.path.join(ws, ".factpull")
    state_path = os.path.join(fpdir, "state.json")
    build_path = os.path.join(fpdir, "build.json")
    ledger_dir = os.path.join(fpdir, "ledger")
    llm_dir = os.path.join(fpdir, "llm")
    toml_path = os.path.join(ws, "factpull.toml")

    # 2. Sources
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_g(config, "sources", "paths"), _g(config, "sources", "exclude"),
                              ws, repo_root=repo_root)
    except sd.DiscoveryError as e:
        _err(f"factpull: {e}")
        raise _Fail(3)
    cp = _load("conversation-pipeline", repo_root)
    table_srcs, conv_srcs, skipped = [], [], 0
    for s in sources:
        kind = _get(s, "kind")
        if kind in ("table", "log"):
            table_srcs.append(s)
        elif cp.is_conversation_source(s):
            conv_srcs.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in _TREE_EXTS:
            table_srcs.append(s)
        else:
            skipped += 1
    if not table_srcs and not conv_srcs:
        _err("factpull: no table or conversation sources found")
        raise _Fail(1)

    # 2a. Up to date
    if not opts["force"] and os.path.exists(state_path):
        info = _read_build(build_path)
        if info is not None:
            scan = sd.compare(sources, state_path)
            if (not _get(scan, "new") and not _get(scan, "changed") and not _get(scan, "removed")
                    and info["config_sha256"] == _sha256_file(toml_path)
                    and info["ledger_sha256"] == _ledger_hash(ledger_dir)
                    and info["factpull"] == _version()
                    and (target != "duckdb" or os.path.exists(duckdb_path))):
                print("Nothing changed since the last build")
                return 0

    # 2b. Own database
    if target == "duckdb" and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others:
            listed = ", ".join(others)
            if not opts["replace"]:
                _err(f"factpull: {duckdb_path} holds objects Factpull did not create: {listed}")
                _err(f"factpull: keep your own tables and views in a separate database file that "
                     f"attaches this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), "
                     f"or run factpull build --replace to drop them")
                return 3
            print(f"Replacing {len(others)} object(s) Factpull did not create: {listed}")

    # 3-5. Tables, profiles, model
    ti = None
    table_set = None
    parts = []
    table_types = []
    table_tables = []
    if table_srcs:
        ti = _load("table-ingest", repo_root)
        try:
            table_set = ti.read_tables(table_srcs, repo_root=repo_root)
        except ti.READ_ERRORS as e:
            _err(f"factpull: {e}")
            raise _Fail(3)
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(_get(table_set, "profiles"), _get(table_set, "inclusions"),
                                     repo_root=repo_root)
        parts.append(table_model)
        table_types = list(_get(table_model, "entity_types"))
        table_tables = list(_get(table_set, "tables"))
    reserved = [_get(et, "name") for et in table_types]

    extra_batches = []
    conv = None
    if conv_srcs:
        # 5a. Conversations
        llm = _load("llm-client", repo_root)
        llm.reset_usage()
        ctx.llm = llm
        mcfg = _get(config, "model")
        ecfg = _get(config, "extract")
        model_name = None if _get(mcfg, "provider") == "none" else _get(mcfg, "extract_model")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_srcs, model=model_name, cache_dir=llm_dir,
                max_chars=_get(ecfg, "chunk_chars"), min_confidence=_get(ecfg, "min_confidence"),
                reserved=reserved, passes=_get(ecfg, "passes"), ledger_dir=ledger_dir,
                now=now, tables=table_tables, repo_root=repo_root)
        except Exception as e:
            names = {c.__name__ for c in type(e).__mro__}
            if "LlmError" in names:
                _err(f"factpull: model call failed ({_get(e, 'category')}): {e}")
                raise _Fail(1)
            if names & {"LedgerError", "RegistryError"}:
                _err(f"factpull: {e}")
                raise _Fail(3)
            raise
        parts.append(_get(conv, "model"))
        extra_batches = list(_get(conv, "batches"))
    elif table_tables:
        # 5b. Parties
        pr = _load("party-resolver", repo_root)
        pb = pr.resolve_parties([], [], table_tables, model=None, cache_dir=llm_dir,
                                reserved=reserved, repo_root=repo_root)
        if _get(pb, "parties"):
            parts.append(_get(pb, "model"))
            extra_batches = list(_get(pb, "batches"))

    print(f"Read {len(table_tables)} table(s) from {len(table_srcs)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    replaced = list(_get(table_set, "replaced")) if table_set is not None else []
    if conv is not None:
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) "
                f"kept, {_get(conv, 'rejected')} rejected")
        if _get(conv, "rejected"):
            reasons = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in reasons.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        line = f"Discrepancies: {opened} open"
        if opened:
            kinds = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for sid, msg in _get(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {msg}")
        replaced += list(_get(conv, "replaced"))
    for sid, n, loc in replaced:
        where = "" if loc is None else f", first at {loc}"
        _err(f"factpull: replaced {n} character(s) that are not valid text in {sid}{where}")

    model = _combine(parts)
    entity_types = list(_get(model, "entity_types"))
    entity_names = [_get(et, "name") for et in entity_types]

    # 6. Project
    dw = _load("dmt-writer", repo_root)
    ctx.project_dir = project_dir
    if os.path.exists(project_dir):
        ctx.backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, ctx.backup, dirs_exist_ok=True)
    ctx.restore = True
    if target == "duckdb":
        db_path = duckdb_path + ".next"
        ctx.next = db_path
        _remove_db(db_path)
    else:
        db_path = duckdb_path
    try:
        dw.write_project(model, project_dir, target, db_path, pg_url, repo_root=repo_root)
    except dw.WriteError as e:
        _err(f"factpull: {e}")
        raise _Fail(3)
    print(f"Model: {len(entity_types)} entities, {len(_get(model, 'relationships'))} "
          f"relationships -> {project_dir}")

    # 7. Deploy
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)
    dmt_command = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.urlsplit(pg_url).password
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(password or "")}

    def run(args):
        try:
            return dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)
        except dr.DmtNotFound as e:
            _err(f"factpull: {e}")
            raise _Fail(3)

    def check(result, cmd):
        if not _get(result, "ok"):
            _report(result, cmd)
            raise _Fail(1)

    def empty(changed, tables):
        try:
            return rl.empty_tables(pg_url, "public", changed, tables, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"factpull: load failed: {e}")
            raise _Fail(1)

    check(run(["compile"]), "compile")
    plan = run(["plan"])
    plan_path = os.path.join(project_dir, "target", "plan.json")
    if target == "postgres":
        # 7r. Replan
        if not _get(plan, "ok") and _get(plan, "exit_code") == 2:
            refused = _refused(plan_path, entity_names)
            if refused:
                _remove(build_path)
                names = empty(refused, entity_names)
                if names:
                    print(f"Emptied {len(names)} table(s) to apply the new model: {', '.join(names)}")
                    ctx.emptied = True
                plan = run(["plan"])
        check(plan, "plan")
        # 7a. Make room
        changed, drops = _room(plan_path)
        if changed:
            _remove(build_path)
            names = empty(changed, entity_names + drops)
            if names:
                print(f"Emptied {len(names)} table(s) whose rows may not fit the new model: "
                      f"{', '.join(names)}; they stay empty until a build succeeds")
                ctx.emptied = True
        ctx.restore = False
    else:
        check(plan, "plan")
    check(run(["apply", "--allow-destructive"]), "apply")

    # 8. Load
    batches = list(ti.table_batches(table_types, table_set, repo_root=repo_root)) \
        if table_set is not None else []
    batches += extra_batches
    schema = "main" if target == "duckdb" else "public"
    try:
        counts = rl.load(target, db_path, pg_url, schema, batches, repo_root=repo_root)
    except rl.LoadError as e:
        _err(f"factpull: load failed: {e}")
        raise _Fail(1)
    for name in entity_names:
        print(f"Loaded {_get(counts, name)} rows into {name}")

    # 9. Test
    test = run(["test"])
    sys.stdout.write(_get(test, "stdout"))
    tests_ok = _get(test, "ok")
    if not tests_ok:
        _report(test, "test")

    # 9a. Swap
    if target == "duckdb":
        try:
            rl.carry_audit(duckdb_path, db_path, repo_root=repo_root)
        except rl.LoadError as e:
            _err(f"factpull: load failed: {e}")
            raise _Fail(1)
        wal = duckdb_path + ".wal"
        _remove(wal)
        os.replace(db_path, duckdb_path)
        if os.path.exists(db_path + ".wal"):
            os.replace(db_path + ".wal", wal)
        ctx.restore = False
        ctx.next = None
        dw.write_project(model, project_dir, target, duckdb_path, pg_url, repo_root=repo_root)

    if not tests_ok:
        _usage(ctx)
        print("Build finished with failing tests")
        return 1

    # 10. State
    sd.save_state(sources, state_path)
    info = {"config_sha256": _sha256_file(toml_path), "factpull": _version(),
            "ledger_sha256": _ledger_hash(ledger_dir)}
    with open(build_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(info, indent=2, sort_keys=True) + "\n")
    _usage(ctx)
    print("Build complete")
    return 0


def main(argv, *, repo_root="."):
    ctx = _Ctx()
    try:
        code = _build(list(argv), repo_root, ctx)
    except _Fail as f:
        code = f.code
        if ctx.restore:
            _put_back(ctx)
        if ctx.emptied:
            _err(_EMPTY_NOTE)
    finally:
        if ctx.backup is not None:
            shutil.rmtree(ctx.backup, ignore_errors=True)
    _usage(ctx)
    return code
