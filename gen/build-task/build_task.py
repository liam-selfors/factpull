"""The ``factpull build`` verb: read a workspace's sources, model them, deploy with dmt, load and test."""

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

USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
TREE_EXTENSIONS = (".json", ".jsonl", ".ndjson", ".xml")
LEDGER_ERROR_NAMES = ("LedgerError", "RegistryError", "CorrectionError")


# ---------------------------------------------------------------- dependency loading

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
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------- helpers

def _fail(message, code):
    print(f"factpull: {message}", file=sys.stderr)
    return code


def _named(error, names):
    return any(cls.__name__ in names for cls in type(error).__mro__)


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for fname in files:
            full = os.path.join(root, fname)
            if os.path.isfile(full):
                rel = os.path.relpath(full, ledger_dir).replace(os.sep, "/")
                entries.append((rel, full))
    h = hashlib.sha256()
    for rel, full in sorted(entries):
        h.update((rel + "\n").encode("utf-8"))
        h.update((_file_sha(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_json(path):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError):
        return None


def _read_build_json(path):
    rec = _read_json(path)
    if not isinstance(rec, dict):
        return None
    for key in ("config_sha256", "ledger_sha256", "factpull"):
        if not isinstance(rec.get(key), str):
            return None
    return rec


def _remove(path):
    if os.path.lexists(path):
        os.remove(path)


def _password(url):
    password = urllib.parse.urlsplit(url).password
    if password is None:
        return ""
    return urllib.parse.unquote(password)


def _with_types(base, entity_types, relationships):
    if isinstance(base, dict):
        return dict(base, entity_types=entity_types, relationships=relationships)
    return dataclasses.replace(base, entity_types=entity_types, relationships=relationships)


def _up_to_date(sd, sources, ws, state_path, build_path, ledger_dir, target, duckdb_path):
    if not (os.path.isfile(state_path) and os.path.isfile(build_path)):
        return False
    rec = _read_build_json(build_path)
    if rec is None:
        return False
    scan = sd.compare(sources, state_path)
    if _get(scan, "new") or _get(scan, "changed") or _get(scan, "removed"):
        return False
    if rec["config_sha256"] != _file_sha(os.path.join(ws, "factpull.toml")):
        return False
    if rec["ledger_sha256"] != _ledger_hash(ledger_dir):
        return False
    if rec["factpull"] != _version():
        return False
    return target != "duckdb" or os.path.exists(duckdb_path)


def _own_entities(project_dir):
    import yaml

    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except Exception:
        return set()
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(entities, list):
        return set()
    return {(e.get("schema"), e.get("name")) for e in entities if isinstance(e, dict)}


def _catalog_rows(con, function, db):
    cur = con.execute(f"SELECT * FROM {function}()")
    columns = [d[0] for d in cur.description]
    rows = []
    for values in cur.fetchall():
        row = dict(zip(columns, values))
        if row.get("internal") or row.get("database_name") != db:
            continue
        rows.append(row)
    return rows


def _other_objects(duckdb_path, project_dir):
    import duckdb

    own = _own_entities(project_dir)
    objects = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]
        for row in _catalog_rows(con, "duckdb_tables", db):
            schema, name = row["schema_name"], row["table_name"]
            if schema == "main" and (name == "factpull_provenance" or name.startswith("dmt_")):
                continue
            if (schema, name) in own:
                continue
            objects.add(f"{schema}.{name} (table)")
        for row in _catalog_rows(con, "duckdb_views", db):
            objects.add(f"{row['schema_name']}.{row['view_name']} (view)")
        for row in _catalog_rows(con, "duckdb_sequences", db):
            objects.add(f"{row['schema_name']}.{row['sequence_name']} (sequence)")
        for row in _catalog_rows(con, "duckdb_functions", db):
            if row.get("function_type") in ("macro", "table_macro"):
                objects.add(f"{row['schema_name']}.{row['function_name']} (macro)")
        for row in _catalog_rows(con, "duckdb_indexes", db):
            objects.add(f"{row['schema_name']}.{row['index_name']} (index)")
        for row in _catalog_rows(con, "duckdb_types", db):
            objects.add(f"{row['schema_name']}.{row['type_name']} (type)")
        for row in _catalog_rows(con, "duckdb_schemas", db):
            if row["schema_name"] != "main":
                objects.add(f"{row['schema_name']} (schema)")
    finally:
        con.close()
    return sorted(objects)


def _refused_tables(project_dir, entity_names):
    plan = _read_json(os.path.join(project_dir, "target", "plan.json"))
    refusals = plan.get("refusals") if isinstance(plan, dict) else None
    if not isinstance(refusals, list) or not refusals:
        return []
    tables = []
    for item in refusals:
        if not isinstance(item, dict) or item.get("code") != "E501":
            return []
        key = item.get("relation_key")
        if not isinstance(key, str) or not key.startswith("public.") or key[len("public."):] not in entity_names:
            return []
        table = key[len("public."):]
        if table not in tables:
            tables.append(table)
    return tables


def _table_of(relation_key):
    return relation_key.partition(".")[2]


def _needs_room(step):
    kind = step.get("kind")
    details = [(reason or {}).get("detail") or {} for reason in (step.get("reasons") or [])]
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _room_plan(project_dir):
    plan = _read_json(os.path.join(project_dir, "target", "plan.json"))
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return [], []
    changed, drops = [], []
    for step in plan["steps"]:
        key = step.get("relation_key")
        if step.get("kind") == "drop_table" and isinstance(key, str):
            drops.append(_table_of(key))
        if _needs_room(step) and isinstance(key, str):
            table = _table_of(key)
            if table not in changed:
                changed.append(table)
    return changed, drops


def _report_dmt(cmd, res):
    print(f"factpull: dmt {cmd} failed (exit {_get(res, 'exit_code')})", file=sys.stderr)
    diagnostics = list(_get(res, "diagnostics"))
    if diagnostics:
        for d in diagnostics:
            print(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                  f"{_get(d, 'code')}: {_get(d, 'message')}", file=sys.stderr)
        return
    lines = _get(res, "stderr").splitlines() + _get(res, "stdout").splitlines()
    lines = [line for line in lines if line.strip()]
    for line in lines[-20:]:
        print("  " + line, file=sys.stderr)


# ---------------------------------------------------------------- main

def main(argv, *, repo_root="."):
    workspace_arg = None
    force = False
    replace = False
    args = list(argv[1:])
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            force = True
        elif arg == "--replace":
            replace = True
        elif arg == "--workspace" and i + 1 < len(args):
            i += 1
            workspace_arg = args[i]
        else:
            return _fail(f"bad argument: {arg}; {USAGE}", 3)
        i += 1

    # Step 1: workspace.
    fp = _load("fp-config", repo_root)
    try:
        workspace = fp.find_workspace(os.getcwd() if workspace_arg is None else workspace_arg)
        config = fp.load_config(workspace)
    except fp.ConfigError as e:
        return _fail(str(e), 3)

    ws = _get(config, "workspace")
    src_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    out_cfg = _get(config, "output")
    target = _get(out_cfg, "target")
    project_dir = _get(out_cfg, "project_dir")
    duckdb_path = _get(out_cfg, "duckdb_path")
    postgres_url = _get(out_cfg, "postgres_url")
    run_dir = os.path.join(ws, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    ledger_dir = os.path.join(run_dir, "ledger")
    cache_dir = os.path.join(run_dir, "llm")

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_get(src_cfg, "paths"), _get(src_cfg, "exclude"), ws, repo_root=repo_root)
    except sd.DiscoveryError as e:
        return _fail(str(e), 3)
    cp = _load("conversation-pipeline", repo_root)
    ingest, convs, skipped = [], [], []
    for s in sources:
        kind = _get(s, "kind")
        if kind == "table":
            ingest.append(s)
        elif cp.is_conversation_source(s):
            convs.append(s)
        elif kind == "tree" and os.path.splitext(_get(s, "path"))[1].lower() in TREE_EXTENSIONS:
            ingest.append(s)
        elif kind == "log":
            ingest.append(s)
        else:
            skipped.append(s)
    if not ingest and not convs:
        return _fail("no table or conversation sources found", 1)

    # Step 2a: up to date.
    if not force and _up_to_date(sd, sources, ws, state_path, build_path, ledger_dir, target, duckdb_path):
        print("Nothing changed since the last build")
        return 0

    # Step 2b: own database.
    if target == "duckdb" and os.path.exists(duckdb_path):
        objects = _other_objects(duckdb_path, project_dir)
        if objects:
            listed = ", ".join(objects)
            if not replace:
                print(f"factpull: {duckdb_path} holds objects Factpull did not create: {listed}",
                      file=sys.stderr)
                print(f"factpull: keep your own tables and views in a separate database file that "
                      f"attaches this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), "
                      f"or run factpull build --replace to drop them", file=sys.stderr)
                return 3
            print(f"Replacing {len(objects)} object(s) Factpull did not create: {listed}")

    # Steps 3 to 5: tables, profiles, model.
    tset = None
    table_model = None
    table_ets, table_rels, tables = [], [], []
    ti = None
    if ingest:
        td = _load("text-decoder", repo_root)
        td.reset_reads()
        ti = _load("table-ingest", repo_root)
        try:
            tset = ti.read_tables(ingest, repo_root=repo_root)
        except ti.READ_ERRORS as e:
            return _fail(str(e), 3)
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(_get(tset, "profiles"), _get(tset, "inclusions"), repo_root=repo_root)
        table_ets = list(_get(table_model, "entity_types"))
        table_rels = list(_get(table_model, "relationships"))
        tables = list(_get(tset, "tables"))
    reserved = [_get(et, "name") for et in table_ets]

    # Step 5a: conversations.
    conv = None
    lc = None
    if convs:
        lc = _load("llm-client", repo_root)
        lc.reset_usage()
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                convs,
                model=None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model"),
                cache_dir=cache_dir,
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=reserved,
                passes=_get(extract_cfg, "passes"),
                ledger_dir=ledger_dir,
                now=now,
                tables=tables,
                repo_root=repo_root,
            )
        except Exception as e:
            if _named(e, ("LlmError",)):
                return _fail(f"model call failed ({_get(e, 'category')}): {e}", 1)
            if _named(e, LEDGER_ERROR_NAMES):
                return _fail(str(e), 3)
            raise

    usage_state = {"done": False}

    def usage_line():
        if conv is None or usage_state["done"]:
            return
        usage_state["done"] = True
        totals = lc.usage_totals()
        calls = int(_get(totals, "calls"))
        cached = int(_get(totals, "cached"))
        if calls + cached == 0:
            return
        unrecorded = int(_get(totals, "unrecorded"))
        line = (f"Model usage: {calls} call(s), {cached} from the cache; input "
                f"{int(_get(totals, 'uncached'))} uncached, {int(_get(totals, 'cache_write'))} cache write, "
                f"{int(_get(totals, 'cache_read'))} cache read; output {int(_get(totals, 'output'))}")
        if cached:
            line += (f" (partial: {cached} repl(ies) came from the cache, and what they cost when "
                     f"first made is not counted)")
        if unrecorded:
            line += f" (partial: {unrecorded} call(s) reported no usage)"
        print(line)

    def finish(code):
        usage_line()
        return code

    # Read lines.
    print(f"Read {len(tables)} table(s) from {len(ingest)} source(s); "
          f"skipped {len(skipped)} source(s) of other kinds")
    ledger = None
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected:
            by_reason = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_reason.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        line = f"Discrepancies: {open_count} open"
        if open_count:
            by_kind = _get(ledger, "open_by_kind")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_kind.items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        print(line)
        for item in _get(conv, "skipped"):
            print(f"factpull: skipped {item[0]}: {item[1]}", file=sys.stderr)

    td = _load("text-decoder", repo_root)
    by_path = {_get(s, "path"): _get(s, "source_id") for s in sources}
    for path, member, encoding in td.reads():
        source_id = by_path.get(path, path)
        if member is None:
            print(f"factpull: read {source_id} as {encoding}", file=sys.stderr)
        else:
            print(f"factpull: read {member} in {source_id} as {encoding}", file=sys.stderr)
    replaced = []
    if tset is not None:
        replaced.extend(_get(tset, "replaced"))
    if conv is not None:
        replaced.extend(_get(conv, "replaced"))
    for source_id, n, location in replaced:
        line = f"factpull: replaced {n} character(s) that are not valid text in {source_id}"
        if location is not None:
            line += f", first at {location}"
        print(line, file=sys.stderr)

    # Step 5b: parties, or the conversation model.
    extra_ets, extra_rels, extra_batches = [], [], []
    if conv is not None:
        conv_model = _get(conv, "model")
        extra_ets = list(_get(conv_model, "entity_types"))
        extra_rels = list(_get(conv_model, "relationships"))
        extra_batches = list(_get(conv, "batches"))
    elif tables:
        pr = _load("party-resolver", repo_root)
        pb = pr.resolve_parties([], [], tables, model=None, cache_dir=cache_dir, reserved=reserved,
                                repo_root=repo_root)
        if _get(pb, "parties"):
            party_model = _get(pb, "model")
            extra_ets = list(_get(party_model, "entity_types"))
            extra_rels = list(_get(party_model, "relationships"))
            extra_batches = list(_get(pb, "batches"))

    # Step 5c: corrections.
    cl = _load("correction-ledger", repo_root)
    try:
        records = list(cl.read(ledger_dir))
    except Exception as e:
        if _named(e, LEDGER_ERROR_NAMES):
            return finish(_fail(str(e), 3))
        raise
    cell_corrections = []
    if records:
        cell_corrections = [r for r in cl.in_force(records)
                            if _get(_get(r, "target"), "kind") == "cell"]
    outcomes = []
    table_batches = []
    if tset is not None:
        table_batches = list(ti.table_batches(table_ets, tset, corrections=cell_corrections,
                                              outcomes=outcomes, repo_root=repo_root))

    correction_ets, correction_batches = [], []
    if records:
        first, last = {}, {}
        for index, record in enumerate(records):
            cid = _get(record, "correction_id")
            first.setdefault(cid, index)
            last[cid] = record
        rows = []
        if conv is not None:
            rows.extend(_get(ledger, "corrections"))
        for outcome in outcomes:
            rows.append(cl.status_row(last[_get(outcome, "correction_id")], _get(outcome, "status"),
                                      _get(outcome, "reason")))
        seen = {_get(row, "correction_id") for row in rows}
        for cid in first:
            if _get(last[cid], "action") == "withdrawn" and cid not in seen:
                rows.append(cl.status_row(last[cid], "withdrawn", None))
        rows.sort(key=lambda row: first.get(_get(row, "correction_id"), len(records)))
        names = {_get(et, "name") for et in table_ets + extra_ets}
        cname = "correction"
        n = 2
        while cname in names:
            cname = f"correction_{n}"
            n += 1
        correction_ets = [cl.entity_type(name=cname, repo_root=repo_root)]
        correction_batches = [cl.batch(rows, name=cname, repo_root=repo_root)]

        statuses = [_get(row, "status") for row in rows]
        print(f"Corrections: {statuses.count('applied')} applied, {statuses.count('not_applied')} "
              f"not applied, {statuses.count('disputed')} disputed")
        for row in rows:
            reason = _get(row, "reason")
            if reason is not None:
                print(f"  {_get(row, 'correction_id')} {_get(row, 'source_id')}: {reason}")
            elif _get(row, "status") == "disputed":
                print(f"  {_get(row, 'correction_id')} {_get(row, 'source_id')}: "
                      f"disputed, see factpull discrepancies")
        if conv is not None:
            observations = []
            for b in _get(ledger, "batches"):
                if _get(b, "entity") == "observation":
                    columns = list(_get(b, "columns"))
                    observations.extend(dict(zip(columns, r)) for r in _get(b, "rows"))
            current = {_get(s, "source_id"): _get(s, "content_hash") for s in sources}
            for item in cl.uncovered(ledger_dir, observations, current, repo_root=repo_root):
                print("  " + _get(item, "message"))

    all_ets = table_ets + extra_ets + correction_ets
    all_rels = table_rels + extra_rels
    batches = table_batches + extra_batches + correction_batches
    base = table_model if table_model is not None else _get(conv, "model")
    model = _with_types(base, all_ets, all_rels)
    entity_names = [_get(et, "name") for et in all_ets]

    # Step 6 onwards: project, deploy, load, test.
    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)
    schema = "main" if target == "duckdb" else "public"
    if target == "duckdb":
        db_path = duckdb_path + ".next"
        _remove(db_path)
        _remove(db_path + ".wal")
    else:
        db_path = duckdb_path

    backup = None
    if os.path.exists(project_dir):
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, dirs_exist_ok=True)

    st = {"applied": False, "emptied": False}

    def put_back():
        if os.path.exists(project_dir):
            shutil.rmtree(project_dir)
        if backup is not None:
            os.replace(backup, project_dir)

    def on_failure():
        if target == "duckdb":
            _remove(db_path)
            _remove(db_path + ".wal")
            put_back()
        elif not st["applied"]:
            put_back()

    def empty_note():
        if st["emptied"]:
            print("factpull: the tables are empty until the next successful build", file=sys.stderr)

    def stop_dmt(cmd, res):
        _report_dmt(cmd, res)
        empty_note()
        on_failure()
        return finish(1)

    def stop_load(error):
        print(f"factpull: load failed: {error}", file=sys.stderr)
        empty_note()
        on_failure()
        return finish(1)

    dmt_command = os.environ.get(DMT_ENV, "dmt")
    env = {"FACTPULL_PG_PASSWORD": _password(postgres_url)}

    def run(args):
        return dr.run_dmt(project_dir, args, dmt_command=dmt_command, env=env)

    try:
        try:
            dw.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
        except Exception:
            on_failure()
            raise
        print(f"Model: {len(all_ets)} entities, {len(all_rels)} relationships -> {project_dir}")

        try:
            res = run(["compile"])
            if not _get(res, "ok"):
                return stop_dmt("compile", res)
            res = run(["plan"])
            if target == "postgres" and not _get(res, "ok") and _get(res, "exit_code") == 2:
                refused = _refused_tables(project_dir, entity_names)
                if refused:
                    _remove(build_path)
                    try:
                        emptied = rl.empty_tables(postgres_url, "public", refused, entity_names,
                                                  repo_root=repo_root)
                    except rl.LoadError as e:
                        return stop_load(e)
                    if emptied:
                        print(f"Emptied {len(emptied)} table(s) to apply the new model: {', '.join(emptied)}")
                        st["emptied"] = True
                    res = run(["plan"])
            if not _get(res, "ok"):
                return stop_dmt("plan", res)
            if target == "postgres":
                changed, drops = _room_plan(project_dir)
                if changed:
                    _remove(build_path)
                    try:
                        emptied = rl.empty_tables(postgres_url, "public", changed, entity_names + drops,
                                                  repo_root=repo_root)
                    except rl.LoadError as e:
                        return stop_load(e)
                    if emptied:
                        print(f"Emptied {len(emptied)} table(s) whose rows may not fit the new model: "
                              f"{', '.join(emptied)}; they stay empty until a build succeeds")
                        st["emptied"] = True
            res = run(["apply", "--allow-destructive"])
            st["applied"] = True
            if not _get(res, "ok"):
                return stop_dmt("apply", res)

            try:
                counts = rl.load(target, db_path, postgres_url, schema, batches, repo_root=repo_root)
            except rl.LoadError as e:
                return stop_load(e)
            for name in entity_names:
                print(f"Loaded {_get(counts, name, 0)} rows into {name}")

            res = run(["test"])
        except dr.DmtNotFound as e:
            print(f"factpull: {e}", file=sys.stderr)
            empty_note()
            on_failure()
            return finish(3)

        test_output = _get(res, "stdout")
        if test_output:
            sys.stdout.write(test_output if test_output.endswith("\n") else test_output + "\n")

        # Step 9a: swap.
        if target == "duckdb":
            try:
                rl.carry_audit(duckdb_path, db_path, repo_root=repo_root)
            except rl.LoadError as e:
                return stop_load(e)
            _remove(duckdb_path + ".wal")
            os.replace(db_path, duckdb_path)
            if os.path.exists(db_path + ".wal"):
                os.replace(db_path + ".wal", duckdb_path + ".wal")
            dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=repo_root)

        if not _get(res, "ok"):
            usage_line()
            print("Build finished with failing tests")
            _report_dmt("test", res)
            return 1

        # Step 10: state.
        sd.save_state(sources, state_path)
        record = {
            "config_sha256": _file_sha(os.path.join(ws, "factpull.toml")),
            "factpull": _version(),
            "ledger_sha256": _ledger_hash(ledger_dir),
        }
        with open(build_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
        usage_line()
        print("Build complete")
        return 0
    finally:
        if backup is not None and os.path.exists(backup):
            shutil.rmtree(backup)
