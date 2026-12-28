"""Discrepancy Task: the `discrepancies`, `resolve` and `correct` verbs."""

import datetime
import difflib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys

import duckdb

STATUS_BY_ACTION = {
    "opened": "open",
    "reopened": "open",
    "resolved": "resolved",
    "accepted": "accepted",
    "closed": "closed",
}

_KIND_ORDER = {
    k: i
    for i, k in enumerate(
        (
            "unstable",
            "value_conflict",
            "superseded",
            "low_support",
            "dropped",
            "contradiction",
            "cross_source",
        )
    )
}

_USAGE_DISCREPANCIES = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
_USAGE_RESOLVE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)
_USAGE_CORRECT = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)
_QUESTION = (
    "What is wrong with it?\n  1. The source is wrong\n  2. Factpull misread the source\n"
    "  3. It isn't a fact at all\nChoose 1, 2 or 3: "
)
_SAY_WHAT = (
    "factpull: say what is wrong: --source-wrong VALUE (the source is wrong), "
    "--misread VALUE (Factpull misread it) or --not-a-fact (it isn't a fact at all)\n"
)
_ANSWERS = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}
_RECORD_FIELDS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")
_EVIDENCE_KEYS = (
    "observation_id",
    "source_id",
    "message_id",
    "location",
    "quote",
    "confidence",
    "entered_by",
)


class _Fail(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


# ---------------------------------------------------------------- loading


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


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
    directory = os.path.join(os.path.abspath(repo_root), "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    path = os.path.join(directory, name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Mods:
    def __init__(self, repo_root):
        self.cfg = _load("fp-config", repo_root)
        self.fl = _load("fact-ledger", repo_root)
        self.dd = _load("discrepancy-detector", repo_root)
        self.cl = _load("correction-ledger", repo_root)


# ---------------------------------------------------------------- public helpers


def default_actor() -> str:
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id: str, action: str, at: str) -> str:
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- arguments


def _present(text):
    return text is not None and text.strip() != ""


def _parse_discrepancies(args):
    p = {"json": False, "all": False, "kind": None, "workspace": None}
    seen = set()
    i = 0
    while i < len(args):
        a = args[i]
        if a in seen:
            return None
        seen.add(a)
        if a in ("--json", "--all"):
            p[a[2:]] = True
            i += 1
        elif a in ("--kind", "--workspace"):
            if i + 1 >= len(args):
                return None
            p[a[2:]] = args[i + 1]
            i += 2
        else:
            return None
    return p


def _parse_resolve(args):
    p = {"id": None, "value": None, "note": None, "actor": None, "workspace": None}
    seen = set()
    i = 0
    while i < len(args):
        a = args[i]
        if a in seen:
            return None
        if a in ("--accept", "--reopen"):
            seen.add(a)
            i += 1
        elif a in ("--value", "--note", "--actor", "--workspace"):
            if i + 1 >= len(args):
                return None
            seen.add(a)
            p[a[2:]] = args[i + 1]
            i += 2
        elif a.startswith("-") or p["id"] is not None:
            return None
        else:
            p["id"] = a
            i += 1
    actions = [x for x in ("--value", "--accept", "--reopen") if x in seen]
    if p["id"] is None or len(actions) != 1:
        return None
    p["action"] = {"--value": "resolved", "--accept": "accepted", "--reopen": "reopened"}[actions[0]]
    return p


_CORRECT_VALUE_OPTS = (
    "--note",
    "--actor",
    "--workspace",
    "--id",
    "--withdraw",
    "--type",
    "--source",
    "--quote",
    "--message",
)
_CORRECT_FLAGS = ("--cell", "--missing", "--source-wrong", "--misread", "--not-a-fact")
_VERB_FLAGS = {"--source-wrong": "source_wrong", "--misread": "misread", "--not-a-fact": "not_a_fact"}


def _parse_correct(args):
    opts = {}
    flags = set()
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in opts or a in flags:
            return None
        if a in _CORRECT_VALUE_OPTS:
            if i + 1 >= len(args):
                return None
            opts[a] = args[i + 1]
            i += 2
        elif a in _CORRECT_FLAGS:
            flags.add(a)
            i += 1
        elif a.startswith("-"):
            return None
        else:
            pos.append(a)
            i += 1
    if not _present(opts.get("--note")):
        return None
    verbs = [_VERB_FLAGS[f] for f in _VERB_FLAGS if f in flags]
    if len(verbs) > 1:
        return None
    verb = verbs[0] if verbs else None
    p = {
        "note": opts["--note"],
        "actor": opts.get("--actor"),
        "workspace": opts.get("--workspace"),
        "verb": verb,
        "pos": pos,
    }
    if "--withdraw" in opts:
        if pos or flags or set(opts) - {"--note", "--actor", "--workspace", "--withdraw"}:
            return None
        p["form"] = "withdraw"
        p["withdraw"] = opts["--withdraw"]
        return p
    if "--missing" in flags:
        if (
            flags != {"--missing"}
            or "--id" in opts
            or len(pos) != 3
            or not _present(pos[2])
            or any(o not in opts for o in ("--type", "--source", "--quote"))
        ):
            return None
        p.update(
            form="missing",
            verb="missing",
            value=pos[2].strip(),
            target={
                "kind": "missing",
                "source_id": opts["--source"],
                "message_id": opts.get("--message"),
                "quote": opts["--quote"],
                "entity_type": opts["--type"],
                "entity_name": pos[0],
                "attribute": pos[1],
            },
        )
        return p
    if any(o in opts for o in ("--type", "--source", "--quote", "--message")):
        return None
    if "--cell" in flags:
        if "--id" in opts or len(pos) not in (3, 4) or verb in ("misread", "not_a_fact"):
            return None
        form, n, verb = "cell", 3, "source_wrong"
    elif "--id" in opts:
        if len(pos) > 1:
            return None
        form, n = "id", 0
        p["id"] = opts["--id"]
    else:
        if len(pos) not in (2, 3):
            return None
        form, n = "name", 2
    raw = pos[n] if len(pos) > n else None
    value = raw.strip() if _present(raw) else None
    if verb in ("source_wrong", "misread") and value is None:
        return None
    if verb == "not_a_fact" and value is not None:
        return None
    p.update(form=form, verb=verb, value=value)
    return p


# ---------------------------------------------------------------- database helpers


def _squash(text):
    return re.sub(r"\s*\n\s*", " ", text).strip()


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def _tables(con):
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
    ).fetchall()
    return {r[0] for r in rows}


def _rows(con, table):
    cur = con.execute("SELECT * FROM main." + _quote_ident(table))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _state(workspace):
    path = os.path.join(workspace, ".factpull", "state.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _latest_runs(con):
    rows = con.execute(
        "SELECT run_id, source_id, pass_no, started_at FROM main.extraction_run"
    ).fetchall()
    best = {}
    for run_id, source_id, pass_no, started_at in rows:
        key = (source_id, pass_no)
        if key not in best or started_at > best[key][1]:
            best[key] = (run_id, started_at)
    return {v[0] for v in best.values()}


def _latest_hashes(con):
    rows = con.execute(
        "SELECT source_id, content_hash, started_at FROM main.extraction_run"
    ).fetchall()
    best = {}
    for source_id, content_hash, started_at in rows:
        if source_id not in best or started_at > best[source_id][1]:
            best[source_id] = (content_hash, started_at)
    return {k: v[0] for k, v in best.items()}


def _evidence(observation_id, obs):
    confidence = obs.get("confidence")
    return {
        "observation_id": observation_id,
        "source_id": obs.get("source_id"),
        "message_id": obs.get("message_id"),
        "location": obs.get("location"),
        "quote": obs.get("quote"),
        "confidence": None if confidence is None else float(confidence),
        "entered_by": obs.get("entered_by"),
    }


def _dedupe(evidence):
    seen = set()
    out = []
    for ev in evidence:
        key = (ev["source_id"], ev["message_id"], ev["quote"], ev["entered_by"])
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out


def _utc(value):
    if value is None:
        return "-"
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=datetime.timezone.utc)
        return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


# ---------------------------------------------------------------- main


def main(argv, *, repo_root=".", now=None, ask=None):
    verb = argv[0]
    if verb == "resolve":
        parsed, usage = _parse_resolve(argv[1:]), _USAGE_RESOLVE
    elif verb == "correct":
        parsed, usage = _parse_correct(argv[1:]), _USAGE_CORRECT
    else:
        parsed, usage = _parse_discrepancies(argv[1:]), _USAGE_DISCREPANCIES
    if parsed is None:
        sys.stderr.write(usage)
        return 3
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mods = _Mods(repo_root)
    try:
        return _run(verb, parsed, mods, repo_root, now, ask)
    except _Fail as fail:
        sys.stderr.write("factpull: " + fail.message + "\n")
        return fail.code


def _run(verb, p, m, repo_root, now, ask):
    try:
        workspace = m.cfg.find_workspace(p["workspace"] or ".")
        config = m.cfg.load_config(workspace)
    except m.cfg.ConfigError as e:
        raise _Fail(str(e), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        raise _Fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        raise _Fail("no database at %s; run factpull build first" % path, 1)
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            if verb == "resolve":
                return _resolve(con, p, m, ledger_dir, path, now)
            if verb == "correct":
                return _correct(con, p, m, ledger_dir, workspace, now, ask)
            return _discrepancies(con, p, m, ledger_dir, workspace, path, repo_root)
        finally:
            con.close()
    except (duckdb.Error, m.fl.LedgerError) as e:
        raise _Fail(_squash(str(e)), 1)
    except m.cl.CorrectionError as e:
        raise _Fail(str(e), 1)


def _require_discrepancy_table(con, path):
    if "discrepancy" not in _tables(con):
        raise _Fail(
            "no discrepancies in %s; build with conversation or document sources first" % path, 1
        )


# ---------------------------------------------------------------- discrepancies


def _discrepancies(con, p, m, ledger_dir, workspace, path, repo_root):
    _require_discrepancy_table(con, path)
    drows = _rows(con, "discrepancy")
    claims = {}
    for c in _rows(con, "claim"):
        claims.setdefault(c.get("claim_key"), c)
    obs_rows = _rows(con, "observation")
    obs_by_id = {}
    for o in obs_rows:
        obs_by_id.setdefault(o.get("observation_id"), o)
    links = {}
    for r in _rows(con, "discrepancy_observation"):
        links.setdefault(r.get("discrepancy_id"), []).append(r.get("observation_id"))

    ledger = m.fl.read(ledger_dir)
    last_action = {}
    for ev in _get(ledger, "events"):
        last_action[_get(ev, "discrepancy_id")] = _get(ev, "action")

    items = []
    for d in drows:
        row = dict(claims.get(d.get("claim_key"), {}))
        row.update(d)
        did = row.get("discrepancy_id")
        if did in last_action:
            status = STATUS_BY_ACTION[last_action[did]]
        else:
            status = row.get("status")
        if not p["all"] and status != "open":
            continue
        if p["kind"] is not None and row.get("kind") != p["kind"]:
            continue
        evidence = [
            _evidence(oid, obs_by_id.get(oid, {})) for oid in sorted(links.get(did, []))
        ]
        opened_at = row.get("opened_at")
        items.append(
            {
                "discrepancy_id": did,
                "kind": row.get("kind"),
                "status": status,
                "claim_key": row.get("claim_key"),
                "entity_type": row.get("entity_type"),
                "entity_name": row.get("entity_name"),
                "subject": row.get("subject"),
                "target_name": row.get("target_name"),
                "current_value": row.get("current_value"),
                "observed_values": row.get("observed_values"),
                "values": str(row.get("observed_values")).split(" / "),
                "source_ids": str(row.get("source_ids")).split(", "),
                "suggested_check": row.get("suggested_check"),
                "opened_at": None if opened_at is None else opened_at.isoformat(),
                "support": int(row.get("support") or 0),
                "runs": int(row.get("runs") or 0),
                "evidence": _dedupe(evidence),
            }
        )
    items.sort(key=lambda it: (_KIND_ORDER.get(it["kind"], len(_KIND_ORDER)), it["discrepancy_id"]))

    if p["kind"] is None or p["kind"] == "uncovered_reading":
        if m.cl.read(ledger_dir):
            current = _state(workspace)
            if current is None:
                current = _latest_hashes(con)
            for u in m.cl.uncovered(ledger_dir, obs_rows, current, repo_root=repo_root):
                oid = _get(u, "observation_id")
                obs = obs_by_id.get(oid, {})
                value = _get(u, "value")
                items.append(
                    {
                        "discrepancy_id": "%s/%s" % (_get(u, "correction_id"), oid),
                        "kind": "uncovered_reading",
                        "status": "open",
                        "claim_key": obs.get("claim_key"),
                        "entity_type": _get(u, "entity_type"),
                        "entity_name": _get(u, "entity_name"),
                        "subject": _get(u, "attribute"),
                        "target_name": None,
                        "current_value": None,
                        "observed_values": value,
                        "values": str(value).split(" / "),
                        "source_ids": [_get(u, "source_id")],
                        "suggested_check": _get(u, "message"),
                        "opened_at": None,
                        "support": 0,
                        "runs": 0,
                        "evidence": [_evidence(oid, obs)],
                    }
                )

    if p["json"]:
        out = []
        for it in items:
            entry = {k: it[k] for k in it if k != "observed_values"}
            entry["evidence"] = [{k: ev[k] for k in _EVIDENCE_KEYS} for ev in it["evidence"]]
            out.append(entry)
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = []
    for it in items:
        first = '%s  %s  %s  %s "%s"' % (
            it["discrepancy_id"],
            it["kind"],
            it["status"],
            it["entity_type"],
            it["entity_name"],
        )
        if it["subject"] is not None:
            first += " %s" % (it["subject"],)
        lines.append(first)
        lines.append("  values: %s" % (it["observed_values"],))
        lines.append("  check: %s" % (it["suggested_check"],))
        for ev in it["evidence"]:
            if ev["message_id"] is not None:
                where = "message %s" % (ev["message_id"],)
            else:
                where = ev["location"]
            line = '  evidence: %s [%s]: "%s"' % (ev["source_id"], where, ev["quote"])
            if ev["entered_by"] is not None:
                line += "  (entered by %s)" % (ev["entered_by"],)
            lines.append(line)
    n = len(items)
    last = "%d %s" % (n, "discrepancy" if n == 1 else "discrepancies")
    if p["all"]:
        last += " (all statuses)"
    lines.append(last)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# ---------------------------------------------------------------- resolve


def _resolve(con, p, m, ledger_dir, path, now):
    _require_discrepancy_table(con, path)
    drows = _rows(con, "discrepancy")
    did = p["id"]
    row = next((r for r in drows if r.get("discrepancy_id") == did), None)
    if row is None:
        raise _Fail("no discrepancy %s" % did, 1)
    action = p["action"]
    if action == "resolved":
        value_kinds = tuple(m.dd.VALUE_KINDS)
        claim_key = row.get("claim_key")
        claim = next((c for c in _rows(con, "claim") if c.get("claim_key") == claim_key), None)
        is_attribute = claim is not None and claim.get("kind") == "attribute"
        if row.get("kind") not in value_kinds or not is_attribute:
            message = (
                "--value has no effect on this %s discrepancy; use --accept to confirm it "
                "or --reopen to reopen it" % row.get("kind")
            )
            if is_attribute:
                other = next(
                    (
                        r
                        for r in drows
                        if r.get("claim_key") == claim_key and r.get("kind") in value_kinds
                    ),
                    None,
                )
                if other is not None:
                    message += ", or set the value on %s (%s)" % (
                        other.get("discrepancy_id"),
                        other.get("kind"),
                    )
            raise _Fail(message, 3)

    ledger = m.fl.read(ledger_dir)
    fingerprint = None
    for ev in _get(ledger, "events"):
        if _get(ev, "discrepancy_id") == did and _get(ev, "fingerprint") is not None:
            fingerprint = _get(ev, "fingerprint")
    if fingerprint is None:
        fingerprint = "|".join(str(row.get("observed_values")).split(" / "))
    event = {
        "event_id": event_id(did, action, now),
        "at": now,
        "discrepancy_id": did,
        "action": action,
        "actor": p["actor"] if p["actor"] is not None else default_actor(),
        "note": p["note"],
        "value": p["value"] if action == "resolved" else None,
        "fingerprint": fingerprint,
    }
    m.fl.append(ledger_dir, [], [], [event])
    sys.stdout.write("Recorded %s for %s. The next build applies it.\n" % (action, did))
    return 0


# ---------------------------------------------------------------- correct


def _stated(obs):
    v = obs.get("stated_value")
    return v if v is not None else obs.get("value")


def _statements(observations, m):
    norm = m.fl.normalize
    canon = m.dd.canonical
    groups = {}
    for o in observations:
        key = (
            o.get("source_id"),
            o.get("message_id"),
            canon(norm(str(_stated(o)))),
            norm(o.get("entity_name")),
            norm(o.get("attribute")),
        )
        groups.setdefault(key, []).append(o)
    statements = []
    for members in groups.values():
        types_by_run = {}
        for o in members:
            types_by_run.setdefault(o.get("run_id"), set()).add(norm(o.get("entity_type")))
        if any(len(t) > 1 for t in types_by_run.values()):
            by_type = {}
            for o in members:
                by_type.setdefault(norm(o.get("entity_type")), []).append(o)
            statements.extend((sub, True) for sub in by_type.values())
        else:
            statements.append((members, False))
    return statements


def _value_text(value, m):
    return m.dd.canonical(m.fl.normalize(str(value)))


def _same_target(a, b, m):
    if _get(a, "kind") != _get(b, "kind"):
        return False
    if _get(a, "kind") != "statement":
        return a == b
    norm = m.fl.normalize
    return (
        _get(a, "source_id") == _get(b, "source_id")
        and _get(a, "message_id") == _get(b, "message_id")
        and _value_text(_get(a, "stated_value"), m) == _value_text(_get(b, "stated_value"), m)
        and all(norm(_get(a, k)) == norm(_get(b, k)) for k in ("entity_name", "attribute", "entity_type"))
    )


def _record(rec, **changes):
    out = {k: _get(rec, k) for k in _RECORD_FIELDS}
    out.update(changes)
    return out


def _correct(con, p, m, ledger_dir, workspace, now, ask):
    actor = p["actor"] if p["actor"] is not None else default_actor()
    note = p["note"]
    if p["form"] == "withdraw":
        cid = p["withdraw"]
        forced = {_get(r, "correction_id"): r for r in m.cl.in_force(m.cl.read(ledger_dir))}
        if cid not in forced:
            raise _Fail("no correction %s in force" % cid, 1)
        rec = _record(forced[cid], action="withdrawn", at=now, actor=actor, note=note)
        m.cl.append(ledger_dir, [rec])
        sys.stdout.write("Withdrew %s. The next build uses the statement as stated.\n" % cid)
        return 0

    verb = p["verb"]
    value = p["value"]
    ledger = None
    claim_key = None
    if p["form"] == "missing":
        target = p["target"]
    elif p["form"] == "cell":
        table, key, column = p["pos"][0], p["pos"][1], p["pos"][2]
        cell = con.execute(
            "SELECT * FROM main.factpull_provenance WHERE entity = ? AND entity_key = ? AND field = ?",
            [table, key, column],
        )
        cols = [d[0] for d in cell.description]
        found = cell.fetchone()
        if found is None:
            raise _Fail("no cell %s in row %s of %s" % (column, key, table), 1)
        prov = dict(zip(cols, found))
        first_col = con.execute("SELECT * FROM main." + _quote_ident(table) + " LIMIT 0").description[0][0]
        if first_col == "%s_key" % table:
            raise _Fail(
                "%s has no key column, so its rows have no lasting name; correct a table with a key column"
                % table,
                1,
            )
        target = {
            "kind": "cell",
            "source_id": prov.get("source_id"),
            "table": table,
            "row_key": key,
            "column": column,
            "stated_value": prov.get("quote"),
        }
    else:
        statement = _find_statement(con, p, m, ledger_dir, workspace, value)
        if statement is None:
            return 1
        members, split = statement
        first = members[0]
        ledger = m.fl.read(ledger_dir)
        claim_key = first.get("claim_key")
        target = {
            "kind": "statement",
            "source_id": first.get("source_id"),
            "message_id": first.get("message_id"),
            "quote": first.get("quote"),
            "stated_value": _stated(first),
            "entity_name": first.get("entity_name"),
            "attribute": first.get("attribute"),
            "entity_type": first.get("entity_type") if split else None,
        }

    if verb is None:
        fn = ask
        if fn is None and sys.stdin.isatty():
            fn = _terminal_ask
        answer = fn(_QUESTION) if fn is not None else None
        verb = _ANSWERS.get(answer)
        if verb is None:
            sys.stderr.write(_SAY_WHAT)
            return 3
        if verb != "not_a_fact" and value is None:
            sys.stderr.write(_USAGE_CORRECT)
            return 3
    if verb == "not_a_fact":
        value = None

    cid = m.cl.correction_id(target, verb, value, actor)
    forced = m.cl.in_force(m.cl.read(ledger_dir))
    if any(_get(r, "correction_id") == cid for r in forced):
        sys.stdout.write("Already recorded: %s.\n" % cid)
        return 0
    records = [
        _record(r, action="withdrawn", at=now)
        for r in forced
        if _get(r, "actor") == actor and _same_target(_get(r, "target"), target, m)
    ]
    records.append(
        {
            "correction_id": cid,
            "at": now,
            "action": "corrected",
            "actor": actor,
            "note": note,
            "verb": verb,
            "target": target,
            "value": value,
        }
    )

    events = []
    dropped_values = []
    if target["kind"] == "statement":
        last_event = {}
        fingerprints = {}
        for ev in _get(ledger, "events"):
            did = _get(ev, "discrepancy_id")
            last_event[did] = ev
            if _get(ev, "fingerprint") is not None:
                fingerprints[did] = _get(ev, "fingerprint")
        stated = _value_text(target["stated_value"], m)
        for kind in m.dd.VALUE_KINDS:
            did = m.dd.discrepancy_id(kind, claim_key)
            ev = last_event.get(did)
            if (
                ev is not None
                and _get(ev, "action") == "resolved"
                and _value_text(_get(ev, "value"), m) == stated
                and (value is None or _value_text(value, m) != stated)
            ):
                events.append(
                    {
                        "event_id": event_id(did, "reopened", now),
                        "at": now,
                        "discrepancy_id": did,
                        "action": "reopened",
                        "actor": actor,
                        "note": "corrected: %s" % cid,
                        "value": None,
                        "fingerprint": fingerprints.get(did),
                    }
                )
                dropped_values.append(_get(ev, "value"))

    m.cl.append(ledger_dir, records)
    if events:
        m.fl.append(ledger_dir, [], [], events)

    if target["kind"] == "cell":
        what = "%s %s %s (%s)" % (target["table"], target["row_key"], target["column"], target["stated_value"])
    else:
        what = '%s "%s"' % (target["source_id"], target["quote"])
    out = "Recorded %s %s: %s now reads %s. The next build applies it.\n" % (
        verb,
        cid,
        what,
        value if value is not None else "not a fact",
    )
    for v in dropped_values:
        out += "The decision that the value is %s no longer counts.\n" % (v,)
    sys.stdout.write(out)
    return 0


def _terminal_ask(question):
    sys.stdout.write(question)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


def _find_statement(con, p, m, ledger_dir, workspace, value):
    norm = m.fl.normalize
    observations = _rows(con, "observation")
    state = _state(workspace)
    if state is not None:
        run_ids = set(m.dd.active_runs(_get(m.fl.read(ledger_dir), "runs"), state))
    else:
        run_ids = _latest_runs(con)
    current = [o for o in observations if o.get("kind") == "attribute" and o.get("run_id") in run_ids]

    if p["form"] == "id":
        oid = p["id"]
        obs = next((o for o in observations if o.get("observation_id") == oid), None)
        if obs is None:
            raise _Fail("no observation %s" % oid, 1)
        name, attribute = norm(obs.get("entity_name")), norm(obs.get("attribute"))
        candidates = [
            o
            for o in current
            if norm(o.get("entity_name")) == name and norm(o.get("attribute")) == attribute
        ]
        for members, split in _statements(candidates, m):
            if any(o.get("observation_id") == oid for o in members):
                return members, split
        return [obs], False

    name_arg, attr_arg = p["pos"][0], p["pos"][1]
    name, attribute = norm(name_arg), norm(attr_arg)
    statements = _statements(
        [o for o in current if norm(o.get("entity_name")) == name and norm(o.get("attribute")) == attribute],
        m,
    )
    found_any = bool(statements)
    if value is not None:
        wanted = _value_text(value, m)
        statements = [s for s in statements if _value_text(_stated(s[0][0]), m) != wanted]
    if len(statements) == 1:
        return statements[0]
    if not statements:
        if found_any:
            raise _Fail('every statement of %s for "%s" already says %s' % (attr_arg, name_arg, value), 1)
        message = 'no statement of %s for "%s"' % (attr_arg, name_arg)
        names = []
        for o in current:
            n = o.get("entity_name")
            if n is not None and n not in names:
                names.append(n)
        closest = difflib.get_close_matches(name_arg, names, n=5, cutoff=0.6)
        if closest:
            message += "; closest: " + ", ".join(closest)
        raise _Fail(message, 1)

    messages = {}
    if "message" in _tables(con):
        for r in _rows(con, "message"):
            messages.setdefault(r.get("message_id"), r)
    lines = []
    for members, _split in statements:
        first = members[0]
        msg = messages.get(first.get("message_id")) if first.get("message_id") is not None else None
        sender = "-" if msg is None or msg.get("sender") is None else str(msg.get("sender"))
        sent_at = "-" if msg is None else _utc(msg.get("sent_at"))
        lines.append(
            '%s  %s  %s  %s  "%s"  = %s'
            % (first.get("observation_id"), first.get("source_id"), sender, sent_at, first.get("quote"), _stated(first))
        )
    lines.append("Name one: factpull correct --id %s ..." % statements[0][0][0].get("observation_id"))
    sys.stdout.write("\n".join(lines) + "\n")
    return None
