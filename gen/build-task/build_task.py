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
_EMPTY_LINE = "factpull: the tables are empty until the next successful build"
_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")
_CATALOG = (
    ("duckdb_tables", "table_name", "table", ""),
    ("duckdb_views", "view_name", "view", ""),
    ("duckdb_sequences", "sequence_name", "sequence", ""),
    ("duckdb_functions", "function_name", "macro",
     " AND function_type IN ('macro', 'table_macro')"),
    ("duckdb_indexes", "index_name", "index", ""),
    ("duckdb_types", "type_name", "type", ""),
    ("duckdb_schemas", "schema_name", "schema", ""),
)


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root() or repo_root, "gen", slug)
    path = os.path.join(d, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) \
            and os.path.realpath(mod.__file__) == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _g(obj, *keys):
    for k in keys:
        obj = _get(obj, k)
    return obj


def _with(base, **kw):
    if isinstance(base, dict):
        return {**base, **kw}
    return dataclasses.replace(base, **kw)


# ---------------------------------------------------------------- helpers

def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _parse(argv):
    workspace, force, replace = None, False, False
    rest = list(argv[1:])
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--workspace" and i + 1 < len(rest):
            workspace = rest[i + 1]
            i += 2
            continue
        if a == "--force":
            force = True
        elif a == "--replace":
            replace = True
        else:
            return a
        i += 1
    return workspace, force, replace


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _ledger_hash(ledger_dir):
    files = []
    for root, _dirs, names in os.walk(ledger_dir):
        for name in names:
            path = os.path.join(root, name)
            if os.path.isfile(path):
                rel = os.path.relpath(path, ledger_dir).replace(os.sep, "/")
                files.append((rel, path))
    h = hashlib.sha256()
    for rel, path in sorted(files):
        h.update(f"{rel}\n{_file_sha(path)}\n".encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _up_to_date(sd, sources, state_path, build_path, config_sha, ledger_dir,
                version, target, duckdb_path):
    if not (os.path.exists(state_path) and os.path.exists(build_path)):
        return False
    rec = _read_json(build_path)
    keys = ("config_sha256", "ledger_sha256", "factpull")
    if not isinstance(rec, dict) or not all(isinstance(rec.get(k), str) for k in keys):
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    if rec["config_sha256"] != config_sha or rec["factpull"] != version \
            or rec["ledger_sha256"] != _ledger_hash(ledger_dir):
        return False
    return target != "duckdb" or os.path.exists(duckdb_path)


def _model_tables(project_dir):
    import yaml
    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"),
                  encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception:
        return set()
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(entities, list):
        return set()
    return {(str(e.get("schema")), str(e.get("name")))
            for e in entities if isinstance(e, dict)}


def _catalog_rows(con, func, name_col, extra):
    cur = con.execute(
        f"SELECT * FROM {func}() WHERE database_name = current_database(){extra}")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    si, ni = cols.index("schema_name"), cols.index(name_col)
    ii = cols.index("internal") if "internal" in cols else None
    return [(r[si], r[ni]) for r in rows if ii is None or not r[ii]]


def _other_objects(path, project_dir):
    import duckdb
    own = _model_tables(project_dir)
    own.add(("main", "factpull_provenance"))
    found = set()
    con = duckdb.connect(path, read_only=True)
    try:
        for func, name_col, kind, extra in _CATALOG:
            for schema, name in _catalog_rows(con, func, name_col, extra):
                if kind == "schema":
                    if schema != "main":
                        found.add(f"{schema} (schema)")
                    continue
                if kind == "table" and ((schema, name) in own or (
                        schema == "main" and name.startswith("dmt_"))):
                    continue
                found.add(f"{schema}.{name} ({kind})")
    finally:
        con.close()
    return sorted(found)


def _remove(*paths):
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def _backup(project_dir):
    if not os.path.isdir(project_dir):
        return None
    tmp = tempfile.mkdtemp(dir=os.path.dirname(os.path.normpath(project_dir)))
    shutil.copytree(project_dir, tmp, symlinks=True, dirs_exist_ok=True)
    return tmp


def _put_back(project_dir, backup):
    shutil.rmtree(project_dir, ignore_errors=True)
    if backup is not None:
        os.replace(backup, project_dir)


def _dmt_failed(res, emptied):
    _err(f"factpull: dmt {_get(res, 'args')[0]} failed (exit {_get(res, 'exit_code')})")
    diags = _get(res, "diagnostics") or []
    if diags:
        for d in diags:
            _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                 f"{_get(d, 'code')}: {_get(d, 'message')}")
    else:
        text = (_get(res, "stderr") or "") + "\n" + (_get(res, "stdout") or "")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        for ln in lines[-20:]:
            _err("  " + ln)
    if emptied:
        _err(_EMPTY_LINE)
    return 1


def _load_failed(error, emptied):
    _err(f"factpull: load failed: {error}")
    if emptied:
        _err(_EMPTY_LINE)
    return 1


def _refused_tables(res, plan_path, names):
    if _get(res, "exit_code") != 2:
        return []
    plan = _read_json(plan_path)
    refusals = plan.get("refusals") if isinstance(plan, dict) else None
    if not isinstance(refusals, list) or not refusals:
        return []
    tables = []
    for r in refusals:
        if not isinstance(r, dict) or r.get("code") != "E501":
            return []
        key = r.get("relation_key")
        if not isinstance(key, str) or not key.startswith("public.") \
                or key[7:] not in names:
            return []
        if key[7:] not in tables:
            tables.append(key[7:])
    return tables


def _needs_room(step):
    kind = step.get("kind")
    details = [r.get("detail", {}) for r in step.get("reasons") or []]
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
        key = step.get("relation_key")
        if not isinstance(key, str):
            continue
        table = key.partition(".")[2]
        if step.get("kind") == "drop_table":
            drops.append(table)
        elif _needs_room(step) and table not in changed:
            changed.append(table)
    return changed, drops


def _print_usage(llm):
    t = llm.usage_totals()
    calls, cached = int(_get(t, "calls")), int(_get(t, "cached"))
    if calls + cached == 0:
        return
    unrecorded = int(_get(t, "unrecorded"))
    line = (f"Model usage: {calls} call(s), {cached} from the cache; input "
            f"{int(_get(t, 'uncached'))} uncached, {int(_get(t, 'cache_write'))} cache write, "
            f"{int(_get(t, 'cache_read'))} cache read; output {int(_get(t, 'output'))}")
    if cached:
        line += (f" (partial: {cached} repl(ies) came from the cache, and what they "
                 f"cost when first made is not counted)")
    if unrecorded:
        line += f" (partial: {unrecorded} call(s) reported no usage)"
    _out(line)


def _flush_usage(usage):
    if usage:
        _print_usage(usage.pop())


def _is_ledger_error(error):
    return any(c.__name__ in ("LedgerError", "RegistryError") for c in type(error).__mro__)


# ---------------------------------------------------------------- main

def main(argv, *, repo_root="."):
    usage = []
    code = _build(list(argv), repo_root, usage)
    _flush_usage(usage)
    return code


def _build(argv, repo_root, usage):
    parsed = _parse(argv)
    if isinstance(parsed, str):
        _err(f"factpull: bad argument: {parsed}; {_USAGE}")
        return 3
    start, force, replace = parsed
    dmt_cmd = os.environ.get(DMT_ENV, "dmt")

    # 1, 2
    fpc = _load("fp-config", repo_root)
    sd = _load("source-discovery", repo_root)
    try:
        workspace = fpc.find_workspace(start or os.getcwd())
        config = fpc.load_config(workspace)
        workspace = _get(config, "workspace")
        sources = list(sd.discover(_g(config, "sources", "paths"),
                                   _g(config, "sources", "exclude"),
                                   workspace, repo_root=repo_root))
    except (fpc.ConfigError, sd.DiscoveryError) as e:
        _err(f"factpull: {e}")
        return 3

    cp = _load("conversation-pipeline", repo_root)
    table_like, conv_sources, skipped = [], [], 0
    for s in sources:
        kind = _get(s, "kind")
        if kind == "table":
            table_like.append(s)
        elif cp.is_conversation_source(s):
            conv_sources.append(s)
        elif kind == "tree" and os.path.splitext(
                os.path.basename(_get(s, "path")))[1].lower() in _TREE_EXTS:
            table_like.append(s)
        elif kind == "log":
            table_like.append(s)
        else:
            skipped += 1
    if not table_like and not conv_sources:
        _err("factpull: no table or conversation sources found")
        return 1

    output = _get(config, "output")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    project_dir = _get(output, "project_dir")
    postgres_url = _get(output, "postgres_url")
    fp_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    ledger_dir = os.path.join(fp_dir, "ledger")
    cache_dir = os.path.join(fp_dir, "llm")
    config_sha = _file_sha(os.path.join(workspace, "factpull.toml"))
    version = _factpull_version()

    # 2a
    if not force and _up_to_date(sd, sources, state_path, build_path, config_sha,
                                 ledger_dir, version, target, duckdb_path):
        _out("Nothing changed since the last build")
        return 0

    # 2b
    if target == "duckdb" and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others:
            listed = ", ".join(others)
            if not replace:
                _err(f"factpull: {duckdb_path} holds objects Factpull did not create: {listed}")
                _err("factpull: keep your own tables and views in a separate database file "
                     f"that attaches this one read-only, ATTACH '{duckdb_path}' AS factpull "
                     "(READ_ONLY), or run factpull build --replace to drop them")
                return 3
            _out(f"Replacing {len(others)} object(s) Factpull did not create: {listed}")

    # 3-5
    td = _load("text-decoder", repo_root)
    ti = None
    table_set = None
    table_model = None
    table_ets, table_rels, tables = [], [], []
    if table_like:
        ti = _load("table-ingest", repo_root)
        td.reset_reads()
        try:
            table_set = ti.read_tables(table_like, repo_root=repo_root)
        except tuple(ti.READ_ERRORS) as e:
            _err(f"factpull: {e}")
            return 3
        tables = _get(table_set, "tables")
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(_get(table_set, "profiles"),
                                     _get(table_set, "inclusions"), repo_root=repo_root)
        table_ets = list(_get(table_model, "entity_types"))
        table_rels = list(_get(table_model, "relationships"))
    table_names = [_get(e, "name") for e in table_ets]

    # 5a
    conv = None
    if conv_sources:
        model_cfg = _get(config, "model")
        extract = _get(config, "extract")
        llm = _load("llm-client", repo_root)
        llm.reset_usage()
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                conv_sources,
                model=None if _get(model_cfg, "provider") == "none"
                else _get(model_cfg, "extract_model"),
                cache_dir=cache_dir,
                max_chars=_get(extract, "chunk_chars"),
                min_confidence=_get(extract, "min_confidence"),
                reserved=list(table_names),
                passes=_get(extract, "passes"),
                ledger_dir=ledger_dir,
                now=now,
                tables=tables,
                repo_root=repo_root)
        except llm.LlmError as e:
            _err(f"factpull: model call failed ({_get(e, 'category')}): {e}")
            return 1
        except Exception as e:
            if _is_ledger_error(e):
                _err(f"factpull: {e}")
                return 3
            raise
        usage.append(llm)

    _out(f"Read {len(tables)} table(s) from {len(table_like)} source(s); "
         f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected:
            line += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        opened = _get(ledger, "open")
        text = f"{opened} open"
        if opened:
            text += " (" + ", ".join(
                f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        _out(f"Discrepancies: {text}, {_get(ledger, 'accepted')} accepted, "
             f"{_get(ledger, 'resolved')} resolved")
        for sid, msg in _get(conv, "skipped"):
            _err(f"factpull: skipped {sid}: {msg}")
    by_path = {_get(s, "path"): _get(s, "source_id") for s in sources}
    for path, member, encoding in td.reads():
        sid = by_path.get(path, path)
        if member is None:
            _err(f"factpull: read {sid} as {encoding}")
        else:
            _err(f"factpull: read {member} in {sid} as {encoding}")
    replaced = list(_get(table_set, "replaced", [])) + list(_get(conv, "replaced", []))
    for sid, n, loc in replaced:
        tail = "" if loc is None else f", first at {loc}"
        _err(f"factpull: replaced {n} character(s) that are not valid text in {sid}{tail}")

    # 5b
    extra_ets, extra_rels, extra_batches = [], [], []
    if conv is not None:
        extra_ets = list(_g(conv, "model", "entity_types"))
        extra_rels = list(_g(conv, "model", "relationships"))
        extra_batches = list(_get(conv, "batches"))
    elif tables:
        pr = _load("party-resolver", repo_root)
        pb = pr.resolve_parties([], [], tables, model=None, cache_dir=cache_dir,
                                reserved=list(table_names), repo_root=repo_root)
        if _get(pb, "parties"):
            extra_ets = list(_g(pb, "model", "entity_types"))
            extra_rels = list(_g(pb, "model", "relationships"))
            extra_batches = list(_get(pb, "batches"))

    # 5c and the table batches of step 8
    cl = _load("correction-ledger", repo_root)
    records = cl.read(ledger_dir)
    cell_corrections = []
    if records:
        cell_corrections = [r for r in cl.in_force(records)
                            if _g(r, "target", "kind") == "cell"]
    outcomes = []
    table_batches = []
    if table_set is not None:
        table_batches = list(ti.table_batches(table_ets, table_set,
                                              corrections=cell_corrections,
                                              outcomes=outcomes, repo_root=repo_root))
    entity_types = table_ets + extra_ets
    relationships = table_rels + extra_rels
    batches = table_batches + extra_batches
    if records:
        first, last = {}, {}
        for i, r in enumerate(records):
            cid = _get(r, "correction_id")
            first.setdefault(cid, i)
            last[cid] = r
        rows = list(_get(_get(conv, "ledger"), "corrections", []))
        for o in outcomes:
            rows.append(cl.status_row(last[_get(o, "correction_id")],
                                      _get(o, "status"), _get(o, "reason")))
        have = {_get(r, "correction_id") for r in rows}
        for cid, r in last.items():
            if _get(r, "action") == "withdrawn" and cid not in have:
                rows.append(cl.status_row(r, "withdrawn", None))
        rows.sort(key=lambda r: first[_get(r, "correction_id")])
        taken = {_get(e, "name") for e in entity_types}
        name, n = "correction", 2
        while name in taken:
            name = f"correction_{n}"
            n += 1
        entity_types.append(cl.entity_type(name=name, repo_root=repo_root))
        batches.append(cl.batch(rows, name=name, repo_root=repo_root))
        statuses = [_get(r, "status") for r in rows]
        _out(f"Corrections: {statuses.count('applied')} applied, "
             f"{statuses.count('not_applied')} not applied, "
             f"{statuses.count('disputed')} disputed")
        for r in rows:
            status = _get(r, "status")
            head = f"  {_get(r, 'correction_id')} {_get(r, 'source_id')}: "
            if status == "not_applied":
                _out(head + str(_get(r, "reason")))
            elif status == "disputed":
                _out(head + "disputed, see factpull discrepancies")

    base = table_model if table_model is not None else _get(conv, "model")
    model = _with(base, entity_types=entity_types, relationships=relationships)
    names = [_get(e, "name") for e in entity_types]

    # 6-10
    rl = _load("record-loader", repo_root)
    dr = _load("dmt-runner", repo_root)
    dw = _load("dmt-writer", repo_root)
    duck = target == "duckdb"
    nxt = duckdb_path + ".next"
    db_path = nxt if duck else duckdb_path
    schema = "main" if duck else "public"
    plan_path = os.path.join(project_dir, "target", "plan.json")
    env = {"FACTPULL_PG_PASSWORD": urllib.parse.unquote(
        urllib.parse.urlsplit(postgres_url).password or "")}

    def run(args):
        return dr.run_dmt(project_dir, args, dmt_command=dmt_cmd, env=env)

    backup = _backup(project_dir)
    pending = True
    emptied = False
    try:
        if duck:
            _remove(nxt, nxt + ".wal")
        try:
            dw.write_project(model, project_dir, target, db_path, postgres_url,
                             repo_root=repo_root)
        except dw.WriteError as e:
            _err(f"factpull: {e}")
            return 3
        _out(f"Model: {len(entity_types)} entities, {len(relationships)} relationships "
             f"-> {project_dir}")

        res = run(["compile"])
        if not _get(res, "ok"):
            return _dmt_failed(res, emptied)
        res = run(["plan"])
        if not duck:
            refused = _refused_tables(res, plan_path, names)
            if refused:
                _remove(build_path)
                try:
                    got = rl.empty_tables(postgres_url, "public", refused, names,
                                          repo_root=repo_root)
                except rl.LoadError as e:
                    return _load_failed(e, emptied)
                if got:
                    _out(f"Emptied {len(got)} table(s) to apply the new model: "
                         f"{', '.join(got)}")
                    emptied = True
                res = run(["plan"])
        if not _get(res, "ok"):
            return _dmt_failed(res, emptied)

        if not duck:
            changed, drops = _room(plan_path)
            if changed:
                _remove(build_path)
                try:
                    got = rl.empty_tables(postgres_url, "public", changed, names + drops,
                                          repo_root=repo_root)
                except rl.LoadError as e:
                    return _load_failed(e, emptied)
                if got:
                    _out(f"Emptied {len(got)} table(s) whose rows may not fit the new model: "
                         f"{', '.join(got)}; they stay empty until a build succeeds")
                    emptied = True

        res = run(["apply", "--allow-destructive"])
        if not duck:
            pending = False
        if not _get(res, "ok"):
            return _dmt_failed(res, emptied)

        try:
            counts = rl.load(target, db_path, postgres_url, schema, batches,
                             repo_root=repo_root)
        except rl.LoadError as e:
            return _load_failed(e, emptied)
        for name in names:
            _out(f"Loaded {_get(counts, name, 0)} rows into {name}")

        test = run(["test"])
        test_out = _get(test, "stdout") or ""
        sys.stdout.write(test_out)
        if test_out and not test_out.endswith("\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()

        if duck:
            try:
                rl.carry_audit(duckdb_path, nxt, repo_root=repo_root)
            except rl.LoadError as e:
                return _load_failed(e, emptied)
            _remove(duckdb_path + ".wal")
            os.replace(nxt, duckdb_path)
            if os.path.exists(nxt + ".wal"):
                os.replace(nxt + ".wal", duckdb_path + ".wal")
            pending = False
            dw.write_project(model, project_dir, target, duckdb_path, postgres_url,
                             repo_root=repo_root)

        if not _get(test, "ok"):
            _dmt_failed(test, False)
            _flush_usage(usage)
            _out("Build finished with failing tests")
            return 1

        sd.save_state(sources, state_path)
        with open(build_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"config_sha256": config_sha, "factpull": version,
                                "ledger_sha256": _ledger_hash(ledger_dir)},
                               indent=2, sort_keys=True) + "\n")
        _flush_usage(usage)
        _out("Build complete")
        return 0
    except dr.DmtNotFound as e:
        _err(f"factpull: {e}")
        if emptied:
            _err(_EMPTY_LINE)
        return 3
    finally:
        if pending:
            if duck:
                _remove(nxt, nxt + ".wal")
            _put_back(project_dir, backup)
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
