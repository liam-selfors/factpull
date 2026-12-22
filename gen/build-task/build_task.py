"""The `factpull build` verb."""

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

_TREE_EXTS = (".json", ".jsonl", ".ndjson", ".xml")
_EXIT3 = {"ConfigError", "DiscoveryError", "TableReadError", "TreeReadError",
          "LogReadError", "DmtNotFound"}
_EMPTY_LINE = "factpull: the tables are empty until the next successful build"
_BUILD_KEYS = ("config_sha256", "factpull", "ledger_sha256")


# ---------------------------------------------------------------- loading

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
    mod_name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.abspath(os.path.join(d, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(obj, name, *default):
    if isinstance(obj, dict):
        return obj.get(name, *default) if default else obj[name]
    return getattr(obj, name, *default)


def _with(obj, **kw):
    if isinstance(obj, dict):
        return {**obj, **kw}
    return dataclasses.replace(obj, **kw)


def _merge(base, extra):
    if base is None:
        return extra
    return _with(base,
                 entity_types=list(_g(base, "entity_types")) + list(_g(extra, "entity_types")),
                 relationships=list(_g(base, "relationships")) + list(_g(extra, "relationships")))


# ---------------------------------------------------------------- helpers

class _ArgError(Exception):
    pass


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


def _sha_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _ledger_hash(ledger_dir):
    entries = []
    for root, _dirs, files in os.walk(ledger_dir):
        for name in files:
            full = os.path.join(root, name)
            if os.path.isfile(full):
                entries.append((os.path.relpath(full, ledger_dir).replace(os.sep, "/"), full))
    h = hashlib.sha256()
    for rel, full in sorted(entries):
        h.update((rel + "\n").encode("utf-8"))
        h.update((_sha_file(full) + "\n").encode("utf-8"))
    return h.hexdigest()


def _factpull_version():
    try:
        return importlib.metadata.version("factpull")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _read_build(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in _BUILD_KEYS):
        return data
    return None


def _remove(*paths):
    for p in paths:
        if os.path.exists(p):
            os.remove(p)


def _pairs(d):
    return ", ".join(f"{k} {v}" for k, v in d.items())


def _model_tables(yaml, project_dir):
    path = os.path.join(project_dir, "models", "factpull.yml")
    try:
        with open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (OSError, ValueError, yaml.YAMLError):
        return set()
    ents = doc.get("entities") if isinstance(doc, dict) else None
    if not isinstance(ents, list):
        return set()
    return {(e.get("schema"), e.get("name")) for e in ents if isinstance(e, dict)}


def _other_objects(duckdb_path, project_dir):
    import duckdb
    import yaml
    own = {("main", "factpull_provenance")} | _model_tables(yaml, project_dir)
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        db = con.execute("SELECT current_database()").fetchone()[0]

        def rows(fn):
            cur = con.execute(f"SELECT * FROM {fn}()")
            names = [d[0] for d in cur.description]
            return [r for r in (dict(zip(names, row)) for row in cur.fetchall())
                    if r["database_name"] == db and not r.get("internal")]

        found = set()
        for r in rows("duckdb_tables"):
            s, n = r["schema_name"], r["table_name"]
            if (s, n) in own or (s == "main" and n.startswith("dmt_")):
                continue
            found.add(f"{s}.{n} (table)")
        for r in rows("duckdb_views"):
            found.add(f"{r['schema_name']}.{r['view_name']} (view)")
        for r in rows("duckdb_sequences"):
            found.add(f"{r['schema_name']}.{r['sequence_name']} (sequence)")
        for r in rows("duckdb_functions"):
            if r["function_type"] in ("macro", "table_macro"):
                found.add(f"{r['schema_name']}.{r['function_name']} (macro)")
        for r in rows("duckdb_indexes"):
            found.add(f"{r['schema_name']}.{r['index_name']} (index)")
        for r in rows("duckdb_types"):
            found.add(f"{r['schema_name']}.{r['type_name']} (type)")
        for r in rows("duckdb_schemas"):
            if r["schema_name"] != "main":
                found.add(f"{r['schema_name']} (schema)")
    finally:
        con.close()
    return sorted(found)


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


def _plan_steps(project_dir):
    path = os.path.join(project_dir, "target", "plan.json")
    try:
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return []
    return plan["steps"]


def _failed(res, cmd):
    print(f"factpull: dmt {cmd} failed (exit {_g(res, 'exit_code')})", file=sys.stderr)
    diags = _g(res, "diagnostics")
    if diags:
        for d in diags:
            print(f"  {_g(d, 'path')}:{_g(d, 'line')}: {_g(d, 'severity')} "
                  f"{_g(d, 'code')}: {_g(d, 'message')}", file=sys.stderr)
        return
    text = (_g(res, "stderr") or "") + "\n" + (_g(res, "stdout") or "")
    lines = [line for line in text.splitlines() if line.strip()]
    for line in lines[-20:]:
        print(f"  {line}", file=sys.stderr)


def _entry(source_id, table, mode, **extra):
    return {"source_id": source_id, "name": _g(table, "name"),
            "columns": list(_g(table, "columns")), "rows": _g(table, "rows"),
            "mode": mode, **extra}


def _provenance(rl, entity, names, off, key_pos, batch_rows, t):
    cols = t["columns"]
    mode = t["mode"]
    sid = t["source_id"]
    log_idx = cols.index("log_line") if mode == "log" else None
    for i, (brow, row) in enumerate(zip(batch_rows, t["rows"])):
        key = "|".join(brow[k] for k in key_pos)
        for j, cell in enumerate(row):
            if cell is None:
                continue
            quote = cell
            if mode == "delimited":
                loc = f"line {t['lines'][i]}, column {cols[j]}"
            elif mode == "sheet":
                loc = f"row {t['lines'][i]}, column {cols[j]} of sheet {t['sheet']}"
            elif mode == "log":
                loc = f"line {row[log_idx]}, field {cols[j]}"
                quote = _g(t["written"][i], cols[j], cell)
            else:
                p = t["pointers"][i][j]
                loc = "document root" if p == "" else f"pointer {p}"
            yield rl.ProvenanceRow(entity=entity, entity_key=key, field=names[j + off],
                                   source_id=sid, location=loc, quote=quote, confidence=1.0)


# ---------------------------------------------------------------- build

class _Build:
    def __init__(self, opts, repo_root):
        self.opts = opts
        self.repo_root = repo_root
        self.emptied = False
        self.dmt = os.environ.get(DMT_ENV, "dmt")

    def _mod(self, slug):
        return _load(slug, self.repo_root)

    def _read(self, s):
        path = _g(s, "path")
        sid = _g(s, "source_id")
        kind = _g(s, "kind")
        stem = os.path.splitext(os.path.basename(path))[0]
        if kind == "table":
            tr = self._mod("tabular-reader")
            if os.path.splitext(path)[1].lower() == ".xlsx":
                out = []
                for sheet in tr.list_sheets(path):
                    t = tr.read_table(path, sheet)
                    out.append(_entry(sid, t, "sheet", lines=_g(t, "lines"), sheet=sheet))
                return out
            t = tr.read_table(path)
            return [_entry(sid, t, "delimited", lines=_g(t, "lines"))]
        fl = self._mod("tree-flattener")
        if kind == "tree":
            flats = fl.flatten(self._mod("tree-reader").read_tree(path), stem)
            return [_entry(sid, f, "pointer", pointers=_g(f, "pointers")) for f in flats]
        lr = self._mod("log-reader").read_log(path)
        flats = fl.flatten(_g(lr, "records"), stem)
        return [_entry(sid, f, "log" if k == 0 else "pointer", pointers=_g(f, "pointers"),
                       written=_g(lr, "written"))
                for k, f in enumerate(flats)]

    def _table_batches(self, rl, model, profiles, tables):
        by_name = {_g(e, "name"): e for e in _g(model, "entity_types")}
        out = []
        for p, t in zip(profiles, tables):
            name = _g(p, "name")
            e = by_name[name]
            fields = _g(e, "fields")
            names = [_g(f, "name") for f in fields]
            types = [_g(f, "type") for f in fields]
            surrogate = not _g(p, "primary_key")
            rows = [[str(i)] + r for i, r in enumerate(t["rows"], 1)] if surrogate else t["rows"]
            key_pos = [names.index(k) for k in _g(e, "primary_key")]
            off = 1 if surrogate else 0
            out.append(rl.RowBatch(entity=name, columns=names, types=types, rows=rows,
                                   provenance=_provenance(rl, name, names, off, key_pos, rows, t)))
        return out

    def _make_room(self, rl, project_dir, postgres_url, model, build_path):
        changed, drops, need = [], [], False
        for step in _plan_steps(project_dir):
            key = step.get("relation_key")
            table = key.rpartition(".")[2] if key else None
            if step.get("kind") == "drop_table" and table:
                drops.append(table)
            if _needs_room(step):
                need = True
                if table and table not in changed:
                    changed.append(table)
        if not need:
            return True
        _remove(build_path)
        tables = [_g(e, "name") for e in _g(model, "entity_types")] + drops
        try:
            names = rl.empty_tables(postgres_url, "public", changed, tables,
                                    repo_root=self.repo_root)
        except rl.LoadError as e:
            print(f"factpull: load failed: {e}", file=sys.stderr)
            return False
        if names:
            print(f"Emptied {len(names)} table(s) whose rows may not fit the new model: "
                  f"{', '.join(names)}; they stay empty until a build succeeds")
            self.emptied = True
        return True

    def run(self):
        rr = self.repo_root
        fc = self._mod("fp-config")
        workspace = fc.find_workspace(self.opts["workspace"] or os.getcwd())
        config = fc.load_config(workspace)
        out = _g(config, "output")
        target = _g(out, "target")
        project_dir = _g(out, "project_dir")
        duckdb_path = _g(out, "duckdb_path")
        postgres_url = _g(out, "postgres_url")
        scfg = _g(config, "sources")
        mcfg = _g(config, "model")
        ecfg = _g(config, "extract")

        # Step 2: sources
        sd = self._mod("source-discovery")
        sources = sd.discover(_g(scfg, "paths"), _g(scfg, "exclude"), workspace, repo_root=rr)
        cp = self._mod("conversation-pipeline")
        conv_sources, read_sources, skipped = [], [], 0
        for s in sources:
            kind = _g(s, "kind")
            if cp.is_conversation_source(s):
                conv_sources.append(s)
            elif kind in ("table", "log") or (
                    kind == "tree"
                    and os.path.splitext(_g(s, "path"))[1].lower() in _TREE_EXTS):
                read_sources.append(s)
            else:
                skipped += 1
        if not conv_sources and not read_sources:
            print("factpull: no table or conversation sources found", file=sys.stderr)
            return 1

        fp_dir = os.path.join(workspace, ".factpull")
        state_path = os.path.join(fp_dir, "state.json")
        build_path = os.path.join(fp_dir, "build.json")
        ledger_dir = os.path.join(fp_dir, "ledger")
        config_sha = _sha_file(os.path.join(workspace, "factpull.toml"))
        version = _factpull_version()
        duck = target == "duckdb"

        # Step 2a: up to date
        if not self.opts["force"]:
            prev = _read_build(build_path)
            if prev is not None and os.path.exists(state_path):
                scan = sd.compare(sources, state_path)
                if (not _g(scan, "new") and not _g(scan, "changed") and not _g(scan, "removed")
                        and prev["config_sha256"] == config_sha
                        and prev["ledger_sha256"] == _ledger_hash(ledger_dir)
                        and prev["factpull"] == version
                        and (not duck or os.path.exists(duckdb_path))):
                    print("Nothing changed since the last build")
                    return 0

        # Step 2b: own database
        if duck and os.path.exists(duckdb_path):
            others = _other_objects(duckdb_path, project_dir)
            if others:
                listing = ", ".join(others)
                if not self.opts["replace"]:
                    print(f"factpull: {duckdb_path} holds objects Factpull did not create: "
                          f"{listing}", file=sys.stderr)
                    print(f"factpull: keep your own tables and views in a separate database "
                          f"file that attaches this one read-only, ATTACH '{duckdb_path}' AS "
                          f"factpull (READ_ONLY), or run factpull build --replace to drop them",
                          file=sys.stderr)
                    return 3
                print(f"Replacing {len(others)} object(s) Factpull did not create: {listing}")

        rl = self._mod("record-loader")
        llm_model = None if _g(mcfg, "provider") == "none" else _g(mcfg, "extract_model")
        cache_dir = os.path.join(fp_dir, "llm")

        # Steps 3 to 5
        tables = []
        model = None
        batches = []
        tables_arg = []
        reserved = []
        if read_sources:
            for s in read_sources:
                tables.extend(self._read(s))
            tp = self._mod("table-profiler")
            profiles = []
            used = set()
            for t in tables:
                p = tp.profile_table(t["name"], t["source_id"], t["columns"], t["rows"])
                name = _g(p, "name")
                if name in used:
                    n = 2
                    while tp.shorten_name(f"{name}_{n}") in used:
                        n += 1
                    name = tp.shorten_name(f"{name}_{n}")
                    p = _with(p, name=name)
                used.add(name)
                profiles.append(p)
            rels = tp.find_relationships(
                profiles, {_g(p, "name"): t["rows"] for p, t in zip(profiles, tables)})
            model = self._mod("table-modeler").build_model(profiles, rels, repo_root=rr)
            tables_arg = [{"source_id": t["source_id"], "entity": _g(p, "name"),
                           "columns": t["columns"], "rows": t["rows"]}
                          for p, t in zip(profiles, tables)]
            reserved = [_g(e, "name") for e in _g(model, "entity_types")]
            batches = self._table_batches(rl, model, profiles, tables)

        # Step 5a: conversations
        conv = None
        if conv_sources:
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            conv = cp.build_conversations(
                conv_sources, model=llm_model, cache_dir=cache_dir,
                max_chars=_g(ecfg, "chunk_chars"), min_confidence=_g(ecfg, "min_confidence"),
                reserved=reserved, passes=_g(ecfg, "passes"), ledger_dir=ledger_dir, now=now,
                tables=tables_arg, repo_root=rr)
            model = _merge(model, _g(conv, "model"))
            batches = batches + list(_g(conv, "batches"))

        print(f"Read {len(tables)} table(s) from {len(read_sources)} source(s); "
              f"skipped {skipped} source(s) of other kinds")
        if conv is not None:
            r = _g(conv, "rejected")
            line = (f"Read {_g(conv, 'conversations')} conversation(s) with "
                    f"{_g(conv, 'messages')} message(s) from {_g(conv, 'sources')} source(s); "
                    f"{_g(conv, 'facts')} fact(s) kept, {r} rejected")
            if r:
                line += f" ({_pairs(_g(conv, 'rejected_by_reason'))})"
            print(line)
            led = _g(conv, "ledger")
            o = _g(led, "open")
            open_part = f"{o} open"
            if o:
                open_part += f" ({_pairs(_g(led, 'open_by_kind'))})"
            print(f"Discrepancies: {open_part}, {_g(led, 'accepted')} accepted, "
                  f"{_g(led, 'resolved')} resolved")
            for sid, msg in _g(conv, "skipped"):
                print(f"factpull: skipped {sid}: {msg}", file=sys.stderr)

        # Step 5b: parties
        if not conv_sources and tables:
            pb = self._mod("party-resolver").resolve_parties(
                [], [], tables_arg, model=llm_model, cache_dir=cache_dir, reserved=reserved,
                repo_root=rr)
            if _g(pb, "parties"):
                model = _merge(model, _g(pb, "model"))
                batches = batches + list(_g(pb, "batches"))

        # Steps 6 to 8
        db_path = duckdb_path + ".next" if duck else duckdb_path
        password = urllib.parse.unquote(urllib.parse.urlsplit(postgres_url).password or "")
        env = {"FACTPULL_PG_PASSWORD": password}
        dr = self._mod("dmt-runner")
        dw = self._mod("dmt-writer")
        entity_types = list(_g(model, "entity_types"))

        backup = None
        if os.path.isdir(project_dir):
            backup = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(project_dir)))
            shutil.copytree(project_dir, backup, dirs_exist_ok=True)
        restore = True
        loaded = False
        try:
            if duck:
                _remove(db_path, db_path + ".wal")
            dw.write_project(model, project_dir, target, db_path, postgres_url, repo_root=rr)
            print(f"Model: {len(entity_types)} entities, "
                  f"{len(_g(model, 'relationships'))} relationships -> {project_dir}")
            for args in (["compile"], ["plan"]):
                res = dr.run_dmt(project_dir, args, dmt_command=self.dmt, env=env)
                if not _g(res, "ok"):
                    _failed(res, args[0])
                    return 1
            if not duck and not self._make_room(rl, project_dir, postgres_url, model,
                                                build_path):
                return 1
            res = dr.run_dmt(project_dir, ["apply", "--allow-destructive"],
                             dmt_command=self.dmt, env=env)
            restore = duck
            if not _g(res, "ok"):
                _failed(res, "apply")
                if self.emptied:
                    print(_EMPTY_LINE, file=sys.stderr)
                return 1
            try:
                counts = rl.load(target, db_path, postgres_url, "main" if duck else "public",
                                 batches, repo_root=rr)
            except rl.LoadError as e:
                print(f"factpull: load failed: {e}", file=sys.stderr)
                if self.emptied:
                    print(_EMPTY_LINE, file=sys.stderr)
                return 1
            loaded = True
            for e in entity_types:
                name = _g(e, "name")
                print(f"Loaded {_g(counts, name)} rows into {name}")
        finally:
            if not loaded:
                if duck:
                    _remove(db_path, db_path + ".wal")
                if restore:
                    if os.path.isdir(project_dir):
                        shutil.rmtree(project_dir)
                    if backup is not None:
                        os.replace(backup, project_dir)
            if backup is not None and os.path.isdir(backup):
                shutil.rmtree(backup)

        # Step 9: test
        test = dr.run_dmt(project_dir, ["test"], dmt_command=self.dmt, env=env)
        sys.stdout.write(_g(test, "stdout"))

        # Step 9a: swap
        if duck:
            _remove(duckdb_path + ".wal")
            os.replace(db_path, duckdb_path)
            if os.path.exists(db_path + ".wal"):
                os.replace(db_path + ".wal", duckdb_path + ".wal")
            dw.write_project(model, project_dir, target, duckdb_path, postgres_url, repo_root=rr)

        if not _g(test, "ok"):
            print("Build finished with failing tests")
            _failed(test, "test")
            return 1

        # Step 10: state
        sd.save_state(sources, state_path)
        with open(build_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"config_sha256": config_sha, "factpull": version,
                                "ledger_sha256": _ledger_hash(ledger_dir)},
                               indent=2, sort_keys=True) + "\n")
        print("Build complete")
        return 0


def main(argv, *, repo_root="."):
    try:
        opts = _parse_args(argv)
    except _ArgError as e:
        print(f"factpull: {e}", file=sys.stderr)
        return 3
    build = _Build(opts, repo_root)
    try:
        return build.run()
    except Exception as e:
        name = type(e).__name__
        if name == "LlmError":
            print(f"factpull: model call failed ({_g(e, 'category')}): {e}", file=sys.stderr)
            return 1
        if name not in _EXIT3:
            raise
        print(f"factpull: {e}", file=sys.stderr)
        if build.emptied:
            print(_EMPTY_LINE, file=sys.stderr)
        return 3
