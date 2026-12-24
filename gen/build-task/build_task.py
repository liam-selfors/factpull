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

USAGE = "usage: factpull build [--workspace DIR] [--force] [--replace]"
TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")
BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")

_MISSING = object()


# --------------------------------------------------------------------------
# Dependency loading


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
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    root = _tool_root()
    if not os.path.isdir(d) and root is not None:
        d = os.path.join(root, "gen", slug)
    path = os.path.join(d, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    mod_file = getattr(mod, "__file__", None) if mod is not None else None
    if mod_file and os.path.realpath(mod_file) == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=_MISSING):
    if isinstance(obj, dict):
        return obj[key] if default is _MISSING else obj.get(key, default)
    return getattr(obj, key) if default is _MISSING else getattr(obj, key, default)


# --------------------------------------------------------------------------
# Helpers


def _out(line):
    print(line, flush=True)


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


def _file_sha256(path):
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
        h.update((_file_sha256(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(doc, dict) and all(isinstance(doc.get(k), str) for k in BUILD_KEYS):
        return doc
    return None


def _read_json_object(path):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _other_objects(duckdb_path, project_dir):
    import duckdb
    import yaml

    own = {"main.factpull_provenance"}
    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        doc = None
    entities = doc.get("entities") if isinstance(doc, dict) else None
    for entry in entities if isinstance(entities, list) else []:
        if isinstance(entry, dict):
            own.add(f"{entry.get('schema')}.{entry.get('name')}")

    db = "database_name = current_database()"
    queries = [
        ("table", f"SELECT schema_name, table_name FROM duckdb_tables() WHERE NOT internal AND {db}"),
        ("view", f"SELECT schema_name, view_name FROM duckdb_views() WHERE NOT internal AND {db}"),
        ("sequence", f"SELECT schema_name, sequence_name FROM duckdb_sequences() WHERE {db}"),
        ("macro", "SELECT schema_name, function_name FROM duckdb_functions() WHERE NOT internal"
                  f" AND function_type IN ('macro', 'table_macro') AND {db}"),
        ("index", f"SELECT schema_name, index_name FROM duckdb_indexes() WHERE {db}"),
        ("type", f"SELECT schema_name, type_name FROM duckdb_types() WHERE NOT internal AND {db}"),
    ]
    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        for kind, query in queries:
            for schema, name in con.execute(query).fetchall():
                key = f"{schema}.{name}"
                if kind == "table" and (key in own or (schema == "main" and name.startswith("dmt_"))):
                    continue
                found.add(f"{key} ({kind})")
        rows = con.execute(
            f"SELECT schema_name FROM duckdb_schemas() WHERE NOT internal AND {db}").fetchall()
        for (schema,) in rows:
            if schema != "main":
                found.add(f"{schema} (schema)")
    finally:
        con.close()
    return sorted(found)


def _is_ledger_error(exc):
    return any(c.__name__ in ("LedgerError", "RegistryError") for c in type(exc).__mro__)


def _report(res, cmd):
    _err(f"factpull: dmt {cmd} failed (exit {_get(res, 'exit_code')})")
    diags = _get(res, "diagnostics")
    if diags:
        for d in diags:
            _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                 f"{_get(d, 'code')}: {_get(d, 'message')}")
    else:
        text = _get(res, "stderr") + "\n" + _get(res, "stdout")
        lines = [line for line in text.splitlines() if line.strip()]
        for line in lines[-20:]:
            _err("  " + line)


def _refused_tables(doc, names):
    keys = {f"public.{n}": n for n in names}
    refusals = doc.get("refusals")
    if not isinstance(refusals, list) or not refusals:
        return []
    if not all(isinstance(r, dict) and r.get("code") == "E501" and r.get("relation_key") in keys
               for r in refusals):
        return []
    return list(dict.fromkeys(keys[r["relation_key"]] for r in refusals))


def _step_table(step):
    return step["relation_key"].split(".", 1)[-1]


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


def _room(doc, names):
    steps = doc.get("steps")
    steps = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []
    changed = list(dict.fromkeys(_step_table(s) for s in steps if _needs_room(s)))
    drops = [_step_table(s) for s in steps if s.get("kind") == "drop_table"]
    return changed, list(names) + drops


def _print_usage(llm):
    if llm is None:
        return
    totals = llm.usage_totals()
    calls = _get(totals, "calls")
    cached = _get(totals, "cached")
    if calls + cached == 0:
        return
    unrecorded = _get(totals, "unrecorded")
    line = (f"Model usage: {int(calls)} call(s), {int(cached)} from the cache; "
            f"input {int(_get(totals, 'uncached'))} uncached, {int(_get(totals, 'cache_write'))} cache write, "
            f"{int(_get(totals, 'cache_read'))} cache read; output {int(_get(totals, 'output'))}")
    if cached:
        line += (f" (partial: {int(cached)} repl(ies) came from the cache, and what they cost "
                 "when first made is not counted)")
    if unrecorded:
        line += f" (partial: {int(unrecorded)} call(s) reported no usage)"
    _out(line)


class _Fail(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# --------------------------------------------------------------------------
# main


def main(argv, *, repo_root="."):
    workspace_arg = None
    force = False
    replace = False
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--force":
            force = True
        elif a == "--replace":
            replace = True
        elif a == "--workspace" and i + 1 < len(args):
            workspace_arg = args[i + 1]
            i += 1
        else:
            _err(f"factpull: bad argument: {a}; {USAGE}")
            return 3
        i += 1

    # 1. Workspace
    cfgmod = _load("fp-config", repo_root)
    try:
        found = cfgmod.find_workspace(workspace_arg or os.getcwd())
        config = cfgmod.load_config(found)
    except cfgmod.ConfigError as exc:
        _err(f"factpull: {exc}")
        return 3
    workspace = _get(config, "workspace")
    sources_cfg = _get(config, "sources")
    model_cfg = _get(config, "model")
    extract_cfg = _get(config, "extract")
    output = _get(config, "output")
    project_dir = _get(output, "project_dir")
    target = _get(output, "target")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")
    duck = target == "duckdb"

    fp_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(fp_dir, "state.json")
    build_path = os.path.join(fp_dir, "build.json")
    ledger_dir = os.path.join(fp_dir, "ledger")
    cache_dir = os.path.join(fp_dir, "llm")

    # 2. Sources
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_get(sources_cfg, "paths"), _get(sources_cfg, "exclude"), workspace,
                              repo_root=repo_root)
    except sd.DiscoveryError as exc:
        _err(f"factpull: {exc}")
        return 3

    cp = _load("conversation-pipeline", repo_root)
    tts = []
    convs = []
    skipped = 0
    for s in sources:
        kind = _get(s, "kind")
        ext = os.path.splitext(os.path.basename(_get(s, "path") or ""))[1].lower()
        if cp.is_conversation_source(s):
            convs.append(s)
        elif kind in ("table", "log") or (kind == "tree" and ext in TREE_EXTS):
            tts.append(s)
        else:
            skipped += 1
    if not tts and not convs:
        _err("factpull: no table or conversation sources found")
        return 1

    with open(os.path.join(workspace, "factpull.toml"), "rb") as f:
        config_sha = hashlib.sha256(f.read()).hexdigest()
    version = _factpull_version()

    # 2a. Up to date
    if not force and os.path.isfile(state_path) and os.path.isfile(build_path):
        doc = _read_build_json(build_path)
        if doc is not None:
            scan = sd.compare(sources, state_path)
            if (not _get(scan, "new") and not _get(scan, "changed") and not _get(scan, "removed")
                    and doc["config_sha256"] == config_sha
                    and doc["ledger_sha256"] == _ledger_hash(ledger_dir)
                    and doc["factpull"] == version
                    and (not duck or os.path.exists(duckdb_path))):
                _out("Nothing changed since the last build")
                return 0

    # 2b. Own database
    if duck and os.path.exists(duckdb_path):
        others = _other_objects(duckdb_path, project_dir)
        if others and not replace:
            _err(f"factpull: {duckdb_path} holds objects Factpull did not create: {', '.join(others)}")
            _err("factpull: keep your own tables and views in a separate database file that attaches "
                 f"this one read-only, ATTACH '{duckdb_path}' AS factpull (READ_ONLY), or run "
                 "factpull build --replace to drop them")
            return 3
        if others:
            _out(f"Replacing {len(others)} object(s) Factpull did not create: {', '.join(others)}")

    # 3-5. Tables and model
    td = _load("text-decoder", repo_root)
    td.reset_reads()
    ti = _load("table-ingest", repo_root)
    table_set = None
    table_entities = []
    relationships = []
    tables = []
    if tts:
        try:
            table_set = ti.read_tables(tts, repo_root=repo_root)
        except ti.READ_ERRORS as exc:
            _err(f"factpull: {exc}")
            return 3
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(_get(table_set, "profiles"), _get(table_set, "inclusions"),
                                     repo_root=repo_root)
        table_entities = list(_get(table_model, "entity_types"))
        relationships = list(_get(table_model, "relationships"))
        tables = list(_get(table_set, "tables"))
    reserved = [_get(e, "name") for e in table_entities]
    entity_types = list(table_entities)
    extra_batches = []

    # 5a. Conversations
    conv = None
    llm = None
    if convs:
        llm = _load("llm-client", repo_root)
        llm.reset_usage()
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
        except llm.LlmError as exc:
            _err(f"factpull: model call failed ({getattr(exc, 'category', '')}): "
                 f"{getattr(exc, 'message', str(exc))}")
            return 1
        except Exception as exc:
            if _is_ledger_error(exc):
                _err(f"factpull: {exc}")
                return 3
            raise
        conv_model = _get(conv, "model")
        entity_types += list(_get(conv_model, "entity_types"))
        relationships += list(_get(conv_model, "relationships"))
        extra_batches = list(_get(conv, "batches"))
    elif tables:
        # 5b. Parties
        pr = _load("party-resolver", repo_root)
        pb = pr.resolve_parties([], [], tables, model=None, cache_dir=cache_dir, reserved=reserved,
                                repo_root=repo_root)
        if _get(pb, "parties"):
            party_model = _get(pb, "model")
            entity_types += list(_get(party_model, "entity_types"))
            relationships += list(_get(party_model, "relationships"))
            extra_batches = list(_get(pb, "batches"))

    # Read lines
    _out(f"Read {len(tables)} table(s) from {len(tts)} source(s); "
         f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with {_get(conv, 'messages')} "
                f"message(s) from {_get(conv, 'sources')} source(s); {_get(conv, 'facts')} fact(s) kept, "
                f"{rejected} rejected")
        if rejected:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(conv, "rejected_by_reason").items()) + ")"
        _out(line)
        ledger = _get(conv, "ledger")
        n_open = _get(ledger, "open")
        line = f"Discrepancies: {n_open} open"
        if n_open:
            line += " (" + ", ".join(f"{k} {v}" for k, v in _get(ledger, "open_by_kind").items()) + ")"
        line += f", {_get(ledger, 'accepted')} accepted, {_get(ledger, 'resolved')} resolved"
        _out(line)
        for item in _get(conv, "skipped"):
            _err(f"factpull: skipped {item[0]}: {item[1]}")
    ids = {_get(s, "path"): _get(s, "source_id") for s in sources}
    for item in td.reads():
        path, member, encoding = item[0], item[1], item[2]
        sid = ids.get(path, path)
        if member is None:
            _err(f"factpull: read {sid} as {encoding}")
        else:
            _err(f"factpull: read {member} in {sid} as {encoding}")
    replaced = list(_get(table_set, "replaced")) if table_set is not None else []
    if conv is not None:
        replaced += list(_get(conv, "replaced"))
    for item in replaced:
        sid, n, location = item[0], item[1], item[2]
        where = "" if location is None else f", first at {location}"
        _err(f"factpull: replaced {n} character(s) that are not valid text in {sid}{where}")

    # 6-10. Project, deploy, load, test, swap, state
    fp = _load("fp-records", repo_root)
    model = fp.LogicalModel(entity_types=entity_types, relationships=relationships)
    names = [_get(e, "name") for e in entity_types]
    next_path = duckdb_path + ".next"
    db_path = next_path if duck else duckdb_path
    dmt_cmd = os.environ.get(DMT_ENV, "dmt")
    password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
    env = {"FACTPULL_PG_PASSWORD": password}
    plan_path = os.path.join(project_dir, "target", "plan.json")

    backup = None
    if os.path.isdir(project_dir):
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, dirs_exist_ok=True)
    run = {"restore": True, "emptied": False}

    writer = _load("dmt-writer", repo_root)
    runner = _load("dmt-runner", repo_root)
    loader = _load("record-loader", repo_root)

    def dmt(dmt_args):
        try:
            return runner.run_dmt(project_dir, dmt_args, dmt_command=dmt_cmd, env=env)
        except runner.DmtNotFound as exc:
            _err(f"factpull: {exc}")
            raise _Fail(3)

    def check(res, cmd):
        if not _get(res, "ok"):
            _report(res, cmd)
            raise _Fail(1)

    def empty(changed, all_tables):
        try:
            return list(loader.empty_tables(postgres_url, "public", changed, all_tables,
                                            repo_root=repo_root))
        except loader.LoadError as exc:
            _err(f"factpull: load failed: {exc}")
            raise _Fail(1)

    try:
        try:
            # 6. Project
            if duck:
                _remove(next_path)
                _remove(next_path + ".wal")
            try:
                writer.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
            except writer.WriteError as exc:
                _err(f"factpull: {exc}")
                raise _Fail(3)
            _out(f"Model: {len(entity_types)} entities, {len(relationships)} relationships -> {project_dir}")

            # 7. Deploy
            check(dmt(["compile"]), "compile")
            plan = dmt(["plan"])
            if not duck and _get(plan, "exit_code") == 2:
                refused = _refused_tables(_read_json_object(plan_path), names)
                if refused:
                    _remove(build_path)
                    emptied = empty(refused, names)
                    if emptied:
                        _out(f"Emptied {len(emptied)} table(s) to apply the new model: {', '.join(emptied)}")
                        run["emptied"] = True
                    plan = dmt(["plan"])
            check(plan, "plan")
            if not duck:
                run["restore"] = False
                changed, all_tables = _room(_read_json_object(plan_path), names)
                if changed:
                    _remove(build_path)
                    emptied = empty(changed, all_tables)
                    if emptied:
                        _out(f"Emptied {len(emptied)} table(s) whose rows may not fit the new model: "
                             f"{', '.join(emptied)}; they stay empty until a build succeeds")
                        run["emptied"] = True
            check(dmt(["apply", "--allow-destructive"]), "apply")

            # 8. Load
            batches = list(ti.table_batches(table_entities, table_set, repo_root=repo_root)) \
                if table_set is not None else []
            batches += extra_batches
            try:
                counts = loader.load(target, db_path, postgres_url, "main" if duck else "public", batches,
                                     repo_root=repo_root)
            except loader.LoadError as exc:
                _err(f"factpull: load failed: {exc}")
                raise _Fail(1)
            run["emptied"] = False
            for name in names:
                _out(f"Loaded {_get(counts, name, 0)} rows into {name}")

            # 9. Test
            test = dmt(["test"])
            text = _get(test, "stdout")
            if text and not text.endswith("\n"):
                text += "\n"
            sys.stdout.write(text)
            sys.stdout.flush()

            # 9a. Swap
            if duck:
                try:
                    loader.carry_audit(duckdb_path, next_path, repo_root=repo_root)
                except loader.LoadError as exc:
                    _err(f"factpull: load failed: {exc}")
                    raise _Fail(1)
                run["restore"] = False
                _remove(duckdb_path + ".wal")
                os.replace(next_path, duckdb_path)
                if os.path.exists(next_path + ".wal"):
                    os.replace(next_path + ".wal", duckdb_path + ".wal")
                writer.write_project(model, project_dir, target, duckdb_path, postgres_url,
                                     repo_root=repo_root)

            ok = _get(test, "ok")
            if ok:
                # 10. State
                sd.save_state(sources, state_path)
                doc = {"config_sha256": config_sha, "factpull": version,
                       "ledger_sha256": _ledger_hash(ledger_dir)}
                os.makedirs(fp_dir, exist_ok=True)
                with open(build_path, "w", encoding="utf-8") as f:
                    f.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
            else:
                _report(test, "test")
            _print_usage(llm)
            _out("Build complete" if ok else "Build finished with failing tests")
            return 0 if ok else 1
        except _Fail as fail:
            if run["restore"]:
                if os.path.isdir(project_dir):
                    shutil.rmtree(project_dir)
                if backup is not None:
                    os.replace(backup, project_dir)
                if duck:
                    _remove(next_path)
                    _remove(next_path + ".wal")
            if run["emptied"]:
                _err("factpull: the tables are empty until the next successful build")
            _print_usage(llm)
            return fail.code
    finally:
        if backup is not None and os.path.isdir(backup):
            shutil.rmtree(backup)
