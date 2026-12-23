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
_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")
_BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")

_OBJECT_QUERIES = (
    ("schema", "SELECT schema_name, NULL FROM duckdb_schemas() "
               "WHERE NOT internal AND database_name = ?"),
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


# --- helpers -----------------------------------------------------------------

def _err(message):
    print(message, file=sys.stderr)


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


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
    path = os.path.abspath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for name in files:
            full = os.path.join(root, name)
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


def _read_build(path):
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read())
    except ValueError:
        return None
    if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in _BUILD_KEYS):
        return data
    return None


def _remove(path):
    if os.path.exists(path):
        os.remove(path)


def _password(url):
    return urllib.parse.unquote(urllib.parse.urlsplit(url).password or "")


def _read_plan(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _table_of(relation_key):
    return relation_key.split(".", 1)[1]


def _step_needs_room(kind, details):
    if kind == "add_column":
        return any(d.get("requires_empty_table") is True for d in details)
    if kind == "alter_column_type":
        return not all(d.get("change") == "widening" for d in details)
    if kind == "alter_column_nullable":
        return any(d.get("nullable") is False for d in details)
    return kind in ("add_constraint", "rebuild_table")


def _needs_room(plan_path):
    plan = _read_plan(plan_path)
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return [], []
    changed, dropped = [], []
    for step in plan["steps"]:
        kind = step.get("kind")
        details = [r["detail"] for r in step.get("reasons", [])]
        if kind == "drop_table":
            dropped.append(_table_of(step["relation_key"]))
        elif _step_needs_room(kind, details):
            table = _table_of(step["relation_key"])
            if table not in changed:
                changed.append(table)
    return changed, dropped


def _refused(plan_path, entity_names):
    plan = _read_plan(plan_path)
    refusals = plan.get("refusals") if isinstance(plan, dict) else None
    if not isinstance(refusals, list) or not refusals:
        return []
    tables = []
    for item in refusals:
        key = item.get("relation_key")
        if (item.get("code") != "E501" or not isinstance(key, str)
                or not key.startswith("public.") or key[len("public."):] not in entity_names):
            return []
        table = key[len("public."):]
        if table not in tables:
            tables.append(table)
    return tables


def _dmt_failed(cmd, result):
    _err(f"factpull: dmt {cmd} failed (exit {_get(result, 'exit_code')})")
    diagnostics = _get(result, "diagnostics")
    if diagnostics:
        for d in diagnostics:
            _err(f"  {_get(d, 'path')}:{_get(d, 'line')}: {_get(d, 'severity')} "
                 f"{_get(d, 'code')}: {_get(d, 'message')}")
        return
    lines = _get(result, "stderr").splitlines() + _get(result, "stdout").splitlines()
    lines = [line for line in lines if line.strip()]
    for line in lines[-20:]:
        _err("  " + line)


def _other_objects(duckdb_path, project_dir):
    import duckdb
    import yaml

    own = set()
    try:
        with open(os.path.join(project_dir, "models", "factpull.yml"), encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        doc = None
    entities = doc.get("entities") if isinstance(doc, dict) else None
    if isinstance(entities, list):
        for entry in entities:
            if isinstance(entry, dict):
                own.add((entry.get("schema"), entry.get("name")))

    found = set()
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        database = con.execute("SELECT current_database()").fetchone()[0]
        for kind, sql in _OBJECT_QUERIES:
            for schema, name in con.execute(sql, [database]).fetchall():
                if kind == "schema":
                    if schema != "main":
                        found.add(f"{schema} (schema)")
                    continue
                if kind == "table" and (
                        (schema == "main" and (name == "factpull_provenance"
                                               or name.startswith("dmt_")))
                        or (schema, name) in own):
                    continue
                found.add(f"{schema}.{name} ({kind})")
    finally:
        con.close()
    return sorted(found)


def _merge(models):
    first = models[0]
    if len(models) == 1:
        return first
    entity_types = [e for m in models for e in _get(m, "entity_types")]
    relationships = [r for m in models for r in _get(m, "relationships")]
    if isinstance(first, dict):
        return {"entity_types": entity_types, "relationships": relationships}
    return dataclasses.replace(first, entity_types=entity_types, relationships=relationships)


# --- main --------------------------------------------------------------------

def main(argv, *, repo_root="."):
    args = list(argv[1:])
    workspace_arg = None
    force = False
    replace = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--workspace" and i + 1 < len(args):
            workspace_arg = args[i + 1]
            i += 2
            continue
        if arg == "--force":
            force = True
        elif arg == "--replace":
            replace = True
        else:
            _err(f"factpull: bad argument: {arg}; {_USAGE}")
            return 3
        i += 1
    return _run(workspace_arg, force, replace, repo_root)


def _run(workspace_arg, force, replace, repo_root):
    # Step 1: workspace.
    fp_config = _load("fp-config", repo_root)
    try:
        workspace = fp_config.find_workspace(workspace_arg or os.getcwd())
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as e:
        _err(f"factpull: {e}")
        return 3

    sources_cfg = _get(config, "sources")
    output = _get(config, "output")
    target = _get(output, "target")
    project_dir = _get(output, "project_dir")
    duckdb_path = _get(output, "duckdb_path")
    postgres_url = _get(output, "postgres_url")

    run_dir = os.path.join(workspace, ".factpull")
    state_path = os.path.join(run_dir, "state.json")
    build_path = os.path.join(run_dir, "build.json")
    ledger_dir = os.path.join(run_dir, "ledger")
    llm_dir = os.path.join(run_dir, "llm")
    toml_path = os.path.join(workspace, "factpull.toml")

    # Step 2: sources.
    sd = _load("source-discovery", repo_root)
    try:
        sources = sd.discover(_get(sources_cfg, "paths"), _get(sources_cfg, "exclude"),
                              workspace, repo_root=repo_root)
    except sd.DiscoveryError as e:
        _err(f"factpull: {e}")
        return 3

    cp = _load("conversation-pipeline", repo_root)
    tabular, convs = [], []
    skipped = 0
    for source in sources:
        kind = _get(source, "kind")
        if kind == "table":
            tabular.append(source)
        elif cp.is_conversation_source(source):
            convs.append(source)
        elif (kind == "tree"
              and os.path.splitext(os.path.basename(_get(source, "path")))[1].lower() in _TREE_EXTS):
            tabular.append(source)
        elif kind == "log":
            tabular.append(source)
        else:
            skipped += 1

    if not tabular and not convs:
        _err("factpull: no table or conversation sources found")
        return 1

    # Step 2a: up to date.
    if not force and os.path.exists(state_path) and os.path.exists(build_path):
        scan = sd.compare(sources, state_path)
        record = _read_build(build_path)
        if (not _get(scan, "new") and not _get(scan, "changed") and not _get(scan, "removed")
                and record is not None
                and record["config_sha256"] == _file_sha(toml_path)
                and record["ledger_sha256"] == _ledger_hash(ledger_dir)
                and record["factpull"] == _version()
                and (target != "duckdb" or os.path.exists(duckdb_path))):
            print("Nothing changed since the last build")
            return 0

    # Step 2b: own database.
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
            print(f"Replacing {len(others)} object(s) Factpull did not create: {listed}")

    # Steps 3 to 5: tables, profiles, model.
    ti = None
    table_set = None
    table_types = []
    tables = []
    models = []
    if tabular:
        ti = _load("table-ingest", repo_root)
        try:
            table_set = ti.read_tables(tabular, repo_root=repo_root)
        except ti.READ_ERRORS as e:
            _err(f"factpull: {e}")
            return 3
        tm = _load("table-modeler", repo_root)
        table_model = tm.build_model(_get(table_set, "profiles"), _get(table_set, "inclusions"),
                                     repo_root=repo_root)
        table_types = list(_get(table_model, "entity_types"))
        tables = _get(table_set, "tables")
        models.append(table_model)
    reserved = [_get(e, "name") for e in table_types]
    extra_batches = []

    # Step 5a: conversations.
    conv = None
    if convs:
        model_cfg = _get(config, "model")
        extract_cfg = _get(config, "extract")
        model_name = None if _get(model_cfg, "provider") == "none" else _get(model_cfg, "extract_model")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            conv = cp.build_conversations(
                convs, model=model_name, cache_dir=llm_dir,
                max_chars=_get(extract_cfg, "chunk_chars"),
                min_confidence=_get(extract_cfg, "min_confidence"),
                reserved=list(reserved), passes=_get(extract_cfg, "passes"),
                ledger_dir=ledger_dir, now=now, tables=tables, repo_root=repo_root)
        except Exception as e:
            names = {c.__name__ for c in type(e).__mro__}
            if "LlmError" in names:
                _err(f"factpull: model call failed ({e.category}): {e}")
                return 1
            if names & {"LedgerError", "RegistryError"}:
                _err(f"factpull: {e}")
                return 3
            raise
        models.append(_get(conv, "model"))
        extra_batches = list(_get(conv, "batches"))

    print(f"Read {len(tables)} table(s) from {len(tabular)} source(s); "
          f"skipped {skipped} source(s) of other kinds")
    if conv is not None:
        rejected = _get(conv, "rejected")
        line = (f"Read {_get(conv, 'conversations')} conversation(s) with "
                f"{_get(conv, 'messages')} message(s) from {_get(conv, 'sources')} source(s); "
                f"{_get(conv, 'facts')} fact(s) kept, {rejected} rejected")
        if rejected != 0:
            by_reason = _get(conv, "rejected_by_reason")
            line += " (" + ", ".join(f"{k} {v}" for k, v in by_reason.items()) + ")"
        print(line)
        ledger = _get(conv, "ledger")
        open_count = _get(ledger, "open")
        head = f"{open_count} open"
        if open_count != 0:
            by_kind = _get(ledger, "open_by_kind")
            head += " (" + ", ".join(f"{k} {v}" for k, v in by_kind.items()) + ")"
        print(f"Discrepancies: {head}, {_get(ledger, 'accepted')} accepted, "
              f"{_get(ledger, 'resolved')} resolved")
        for item in _get(conv, "skipped"):
            _err(f"factpull: skipped {item[0]}: {item[1]}")

    # Step 5b: parties.
    if not convs and tables:
        pr = _load("party-resolver", repo_root)
        party = pr.resolve_parties([], [], tables, model=None, cache_dir=llm_dir,
                                   reserved=list(reserved), repo_root=repo_root)
        if _get(party, "parties"):
            models.append(_get(party, "model"))
            extra_batches = list(_get(party, "batches"))

    model = _merge(models)
    entity_names = [_get(e, "name") for e in _get(model, "entity_types")]

    dw = _load("dmt-writer", repo_root)
    dr = _load("dmt-runner", repo_root)
    rl = _load("record-loader", repo_root)

    duck = target == "duckdb"
    next_path = duckdb_path + ".next"
    db_path = next_path if duck else duckdb_path
    schema = "main" if duck else "public"
    plan_path = os.path.join(project_dir, "target", "plan.json")

    had_project = os.path.exists(project_dir)
    backup = None
    if had_project:
        backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
        shutil.copytree(project_dir, backup, symlinks=True, dirs_exist_ok=True)

    st = {"applied": False, "emptied": False}

    def put_back():
        if os.path.exists(project_dir):
            shutil.rmtree(project_dir)
        if had_project:
            os.replace(backup, project_dir)

    def fail(code):
        if duck:
            _remove(next_path)
            _remove(next_path + ".wal")
            put_back()
        elif not st["applied"]:
            put_back()
        if st["emptied"]:
            _err("factpull: the tables are empty until the next successful build")
        return code

    try:
        # Step 6: project.
        if duck:
            _remove(next_path)
            _remove(next_path + ".wal")
        try:
            dw.write_project(model, project_dir, target, db_path, postgres_url, repo_root=repo_root)
        except dw.WriteError as e:
            _err(f"factpull: {e}")
            return fail(3)
        print(f"Model: {len(entity_names)} entities, "
              f"{len(_get(model, 'relationships'))} relationships -> {project_dir}")

        dmt_command = os.environ.get(DMT_ENV, "dmt")
        env = {"FACTPULL_PG_PASSWORD": _password(postgres_url)}

        def run(dmt_args):
            return dr.run_dmt(project_dir, dmt_args, dmt_command=dmt_command, env=env)

        try:
            # Step 7: deploy.
            result = run(["compile"])
            if not _get(result, "ok"):
                _dmt_failed("compile", result)
                return fail(1)
            result = run(["plan"])
            if not _get(result, "ok"):
                refused = []
                if not duck and _get(result, "exit_code") == 2:
                    refused = _refused(plan_path, entity_names)
                if not refused:
                    _dmt_failed("plan", result)
                    return fail(1)
                # Step 7r: replan.
                _remove(build_path)
                try:
                    names = rl.empty_tables(postgres_url, "public", refused, entity_names,
                                            repo_root=repo_root)
                except rl.LoadError as e:
                    _err(f"factpull: load failed: {e}")
                    return fail(1)
                if names:
                    print(f"Emptied {len(names)} table(s) to apply the new model: "
                          f"{', '.join(names)}")
                    st["emptied"] = True
                result = run(["plan"])
                if not _get(result, "ok"):
                    _dmt_failed("plan", result)
                    return fail(1)
            if not duck:
                # Step 7a: make room.
                changed, dropped = _needs_room(plan_path)
                if changed:
                    _remove(build_path)
                    try:
                        names = rl.empty_tables(postgres_url, "public", changed,
                                                entity_names + dropped, repo_root=repo_root)
                    except rl.LoadError as e:
                        _err(f"factpull: load failed: {e}")
                        return fail(1)
                    if names:
                        print(f"Emptied {len(names)} table(s) whose rows may not fit the new "
                              f"model: {', '.join(names)}; they stay empty until a build succeeds")
                        st["emptied"] = True
            result = run(["apply", "--allow-destructive"])
            st["applied"] = True
            if not _get(result, "ok"):
                _dmt_failed("apply", result)
                return fail(1)

            # Step 8: load.
            batches = []
            if tabular:
                batches = list(ti.table_batches(table_types, table_set, repo_root=repo_root))
            batches += extra_batches
            try:
                counts = rl.load(target, db_path, postgres_url, schema, batches,
                                 repo_root=repo_root)
            except rl.LoadError as e:
                _err(f"factpull: load failed: {e}")
                return fail(1)
            for name in entity_names:
                print(f"Loaded {counts[name]} rows into {name}")

            # Step 9: test.
            test = run(["test"])
        except dr.DmtNotFound as e:
            _err(f"factpull: {e}")
            return fail(3)

        test_out = _get(test, "stdout")
        if test_out:
            print(test_out, end="" if test_out.endswith("\n") else "\n")

        # Step 9a: swap.
        if duck:
            try:
                rl.carry_audit(duckdb_path, next_path, repo_root=repo_root)
            except rl.LoadError as e:
                _err(f"factpull: load failed: {e}")
                return fail(1)
            _remove(duckdb_path + ".wal")
            os.replace(next_path, duckdb_path)
            if os.path.exists(next_path + ".wal"):
                os.replace(next_path + ".wal", duckdb_path + ".wal")
            dw.write_project(model, project_dir, target, duckdb_path, postgres_url,
                             repo_root=repo_root)

        if not _get(test, "ok"):
            print("Build finished with failing tests")
            _dmt_failed("test", test)
            return 1
        print("Build complete")

        # Step 10: state.
        sd.save_state(sources, state_path)
        record = {"config_sha256": _file_sha(toml_path), "factpull": _version(),
                  "ledger_sha256": _ledger_hash(ledger_dir)}
        with open(build_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
        return 0
    finally:
        if backup is not None and os.path.exists(backup):
            shutil.rmtree(backup)
