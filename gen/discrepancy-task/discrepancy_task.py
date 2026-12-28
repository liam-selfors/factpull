"""Discrepancy Task: the `discrepancies`, `resolve` and `correct` verbs."""

import datetime as _dt
import difflib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys
import types

import duckdb

STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved",
                    "accepted": "accepted", "closed": "closed"}

_OPTION = re.compile(r"--[A-Za-z][A-Za-z0-9-]*")

_USAGE = {
    "discrepancies": "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n",
    "resolve": "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
               "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n",
    "correct": "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
               "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] "
               "| factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE "
               "| factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
               "[--message ID] --note NOTE | factpull correct --withdraw CORRECTION_ID --note NOTE\n",
}

_CELL_ONLY = ("a table cell is corrected as wrong in the source: "
              "factpull correct --cell TABLE KEY COLUMN VALUE --note NOTE")

_SAY_WHAT = ("say what is wrong: --source-wrong VALUE (the source is wrong), --misread VALUE "
             "(Factpull misread it) or --not-a-fact (it isn't a fact at all)")

_QUESTION = ("What is wrong with it?\n  1. The source is wrong\n  2. Factpull misread the source\n"
             "  3. It isn't a fact at all\nChoose 1, 2 or 3: ")

_CHOICES = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}

_SPEC = {
    "discrepancies": ({"--json", "--all"}, {"--kind", "--workspace"}),
    "resolve": ({"--accept", "--reopen"}, {"--value", "--note", "--actor", "--workspace"}),
    "correct": ({"--cell", "--missing", "--source-wrong", "--misread", "--not-a-fact"},
                {"--note", "--actor", "--workspace", "--id", "--type", "--source", "--quote",
                 "--message", "--withdraw"}),
}

_VERB_FLAGS = (("--source-wrong", "source_wrong"), ("--misread", "misread"), ("--not-a-fact", "not_a_fact"))
_MISSING_ONLY = ("--type", "--source", "--quote", "--message")
_RECORD_KEYS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")

_KIND_ORDER = {k: i for i, k in enumerate(
    ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source"))}


# ---------------------------------------------------------------- helpers

def default_actor() -> str:
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id: str, action: str, at: str) -> str:
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _flat(exc):
    return re.sub(r"\s*\n\s*", " ", str(exc)).strip()


def _filled(text):
    return text.strip() if text is not None and text.strip() else None


def _squash(text):
    return re.sub(r"\s+", " ", text).casefold()


def _stated(o):
    return o.get("stated_value") if o.get("stated_value") is not None else o.get("value")


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen" and os.path.dirname(here) != here:
        here = os.path.dirname(here)
    return os.path.dirname(here)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _tables(con):
    return {r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}


def _rows(con, name):
    if name not in _tables(con):
        return []
    cur = con.execute(f'SELECT * FROM main."{name}"')
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _last_events(events):
    last = {}
    for e in events:
        last[_get(e, "discrepancy_id")] = e
    return last


def _fingerprint(events, did, observed):
    fp = None
    for e in events:
        if _get(e, "discrepancy_id") == did and _get(e, "fingerprint") is not None:
            fp = _get(e, "fingerprint")
    return fp if fp is not None else "|".join((observed or "").split(" / "))


def _state(c):
    path = os.path.join(c.workspace, ".factpull", "state.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def _ask_stdin(question):
    sys.stdout.write(question)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


# ---------------------------------------------------------------- arguments

def _parse(args, flags, valued):
    opts, pos = {}, []
    i = 0
    while i < len(args):
        a = args[i]
        if _OPTION.fullmatch(a):
            if a in opts or (a not in flags and a not in valued):
                return None
            if a in valued:
                if i + 1 >= len(args) or _OPTION.fullmatch(args[i + 1]):
                    return None
                opts[a] = args[i + 1]
                i += 2
                continue
            opts[a] = True
        else:
            pos.append(a)
        i += 1
    return opts, pos


def _check_discrepancies(opts, pos):
    return None if pos else {}


def _check_resolve(opts, pos):
    if len(pos) != 1 or sum(k in opts for k in ("--value", "--accept", "--reopen")) != 1:
        return None
    return {"id": pos[0]}


def _check_correct(opts, pos):
    verbs = [v for f, v in _VERB_FLAGS if f in opts]
    forms = [f for f in ("--id", "--cell", "--missing", "--withdraw") if f in opts]
    if len(verbs) > 1 or len(forms) > 1:
        return None
    verb = verbs[0] if verbs else None
    form = forms[0] if forms else None
    if form == "--cell" and verb in ("misread", "not_a_fact"):
        return "cell"
    if _filled(opts.get("--note")) is None or (
            form != "--missing" and any(k in opts for k in _MISSING_ONLY)):
        return None
    plan = {"note": opts["--note"], "verb": verb}
    if form == "--withdraw":
        return None if pos or verb else dict(plan, form="withdraw", id=opts["--withdraw"])
    if form == "--missing":
        value = _filled(pos[2]) if len(pos) == 3 else None
        if (verb or value is None or _filled(opts.get("--quote")) is None
                or "--type" not in opts or "--source" not in opts):
            return None
        return dict(plan, form="missing", verb="missing", name=pos[0], attribute=pos[1], value=value,
                    quote=opts["--quote"], type=opts["--type"], source=opts["--source"],
                    message=opts.get("--message"))
    if form == "--cell":
        value = _filled(pos[3]) if len(pos) == 4 else None
        if value is None:
            return None
        return dict(plan, form="cell", verb="source_wrong", table=pos[0], key=pos[1], column=pos[2],
                    value=value)
    n = 0 if form == "--id" else 2
    if len(pos) not in (n, n + 1):
        return None
    value = _filled(pos[n]) if len(pos) > n else None
    if (verb in ("source_wrong", "misread") and value is None) or (verb == "not_a_fact" and value is not None):
        return None
    return dict(plan, form="statement", id=opts.get("--id"), head=pos[:n], value=value)


_CHECK = {"discrepancies": _check_discrepancies, "resolve": _check_resolve, "correct": _check_correct}


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=".", now=None, ask=None) -> int:
    verb = argv[0]
    flags, valued = _SPEC[verb]
    parsed = _parse(argv[1:], flags, valued)
    plan = None if parsed is None else _CHECK[verb](*parsed)
    if plan is None:
        sys.stderr.write(_USAGE[verb])
        return 3
    if plan == "cell":
        return _fail(_CELL_ONLY, 3)
    opts = parsed[0]

    cfg = _load("fp-config", repo_root)
    try:
        workspace = cfg.find_workspace(opts.get("--workspace", "."))
        config = cfg.load_config(workspace)
    except cfg.ConfigError as exc:
        return _fail(str(exc), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail(f"no database at {path}; run factpull build first", 1)

    fl = _load("fact-ledger", repo_root)
    cl = _load("correction-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    c = types.SimpleNamespace(
        fl=fl, cl=cl, dd=dd, repo_root=repo_root, workspace=workspace,
        ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
        now=now if now is not None else _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        actor=opts.get("--actor", default_actor()), ask=ask, opts=opts, ledger=None,
        canon=lambda v: dd.canonical(fl.normalize(None if v is None else str(v))))
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            if verb != "correct" and "discrepancy" not in _tables(con):
                return _fail(f"no discrepancies in {path}; build with conversation or document sources first", 1)
            return _RUN[verb](c, con, plan)
        finally:
            con.close()
    except (duckdb.Error, fl.LedgerError) as exc:
        return _fail(_flat(exc), 1)
    except cl.CorrectionError as exc:
        return _fail(str(exc), 1)


# ---------------------------------------------------------------- discrepancies

def _evidence(oids, obs_by_id):
    out, seen = [], set()
    for oid in oids:
        o = obs_by_id.get(oid, {})
        conf = o.get("confidence")
        item = {"observation_id": oid, "source_id": o.get("source_id"), "message_id": o.get("message_id"),
                "location": o.get("location"), "quote": o.get("quote"),
                "confidence": None if conf is None else float(conf), "entered_by": o.get("entered_by")}
        key = (item["source_id"], item["message_id"], item["quote"], item["entered_by"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _current_hashes(c, con):
    state = _state(c)
    if state is not None:
        return state
    best = {}
    for source_id, content_hash, started_at in con.execute(
            "SELECT source_id, content_hash, started_at FROM main.extraction_run").fetchall():
        if source_id not in best or started_at > best[source_id][0]:
            best[source_id] = (started_at, content_hash)
    return {s: h for s, (_, h) in best.items()}


def _discrepancies(c, con, plan):
    opts = c.opts
    kind = opts.get("--kind")
    show_all = "--all" in opts
    claims = {}
    for cl_row in _rows(con, "claim"):
        claims.setdefault(cl_row["claim_key"], cl_row)
    obs_rows = _rows(con, "observation")
    obs_by_id = {o.get("observation_id"): o for o in obs_rows}
    links = {}
    for link in sorted(_rows(con, "discrepancy_observation"), key=lambda r: r["observation_id"]):
        links.setdefault(link["discrepancy_id"], []).append(link["observation_id"])
    last = _last_events(_get(c.fl.read(c.ledger_dir), "events"))

    items = []
    for r in _rows(con, "discrepancy"):
        ev = last.get(r["discrepancy_id"])
        status = STATUS_BY_ACTION[_get(ev, "action")] if ev is not None else r["status"]
        if (show_all or status == "open") and (kind is None or r["kind"] == kind):
            claim = claims.get(r["claim_key"], {})
            opened = r.get("opened_at")
            items.append({
                "discrepancy_id": r["discrepancy_id"], "kind": r["kind"], "status": status,
                "claim_key": r["claim_key"], "entity_type": claim.get("entity_type"),
                "entity_name": claim.get("entity_name"), "subject": claim.get("subject"),
                "target_name": claim.get("target_name"), "current_value": claim.get("current_value"),
                "values": r["observed_values"].split(" / "), "source_ids": r["source_ids"].split(", "),
                "suggested_check": r["suggested_check"],
                "opened_at": opened.isoformat() if opened is not None else None,
                "support": int(claim.get("support") or 0), "runs": int(claim.get("runs") or 0),
                "evidence": _evidence(links.get(r["discrepancy_id"], []), obs_by_id)})
    items.sort(key=lambda it: (_KIND_ORDER.get(it["kind"], len(_KIND_ORDER)), it["discrepancy_id"]))

    if kind in (None, "uncovered_reading") and c.cl.read(c.ledger_dir):
        current = _current_hashes(c, con)
        for u in c.cl.uncovered(c.ledger_dir, obs_rows, current, repo_root=c.repo_root):
            oid = _get(u, "observation_id")
            o = obs_by_id.get(oid, {})
            items.append({
                "discrepancy_id": f"{_get(u, 'correction_id')}/{oid}", "kind": "uncovered_reading",
                "status": "open", "claim_key": o.get("claim_key"), "entity_type": _get(u, "entity_type"),
                "entity_name": _get(u, "entity_name"), "subject": _get(u, "attribute"),
                "target_name": None, "current_value": None,
                "values": str(_get(u, "value")).split(" / "), "source_ids": [_get(u, "source_id")],
                "suggested_check": _get(u, "message"), "opened_at": None, "support": 0, "runs": 0,
                "evidence": _evidence([oid], obs_by_id)})

    if "--json" in opts:
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0
    lines = []
    for it in items:
        head = f'{it["discrepancy_id"]}  {it["kind"]}  {it["status"]}  {it["entity_type"]} "{it["entity_name"]}"'
        if it["subject"] is not None:
            head += f' {it["subject"]}'
        lines += [head, "  values: " + " / ".join(it["values"]), f'  check: {it["suggested_check"]}']
        for e in it["evidence"]:
            where = f'message {e["message_id"]}' if e["message_id"] is not None else e["location"]
            line = f'  evidence: {e["source_id"]} [{where}]: "{e["quote"]}"'
            if e["entered_by"] is not None:
                line += f'  (entered by {e["entered_by"]})'
            lines.append(line)
    n = len(items)
    lines.append(f"{n} {'discrepancy' if n == 1 else 'discrepancies'}" + (" (all statuses)" if show_all else ""))
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# ---------------------------------------------------------------- resolve

def _resolve(c, con, plan):
    opts, did, kinds = c.opts, plan["id"], c.dd.VALUE_KINDS
    rows = _rows(con, "discrepancy")
    row = next((r for r in rows if r["discrepancy_id"] == did), None)
    if row is None:
        return _fail(f"no discrepancy {did}", 1)
    if "--value" in opts:
        claim = next((r for r in _rows(con, "claim") if r["claim_key"] == row["claim_key"]), {})
        attr = claim.get("kind") == "attribute"
        if row["kind"] not in kinds or not attr:
            msg = (f"--value has no effect on this {row['kind']} discrepancy; "
                   "use --accept to confirm it or --reopen to reopen it")
            other = next((r for r in rows if attr and r["claim_key"] == row["claim_key"] and r["kind"] in kinds),
                         None)
            if other is not None:
                msg += f", or set the value on {other['discrepancy_id']} ({other['kind']})"
            return _fail(msg, 3)
        action, value = "resolved", opts["--value"]
    else:
        action, value = ("accepted" if "--accept" in opts else "reopened"), None
    events = _get(c.fl.read(c.ledger_dir), "events")
    event = {"event_id": event_id(did, action, c.now), "at": c.now, "discrepancy_id": did, "action": action,
             "actor": c.actor, "note": opts.get("--note"), "value": value,
             "fingerprint": _fingerprint(events, did, row["observed_values"])}
    c.fl.append(c.ledger_dir, [], [], [event])
    sys.stdout.write(f"Recorded {action} for {did}. The next build applies it.\n")
    return 0


# ---------------------------------------------------------------- correct

def _current_runs(c, con):
    state = _state(c)
    if state is not None:
        return set(c.dd.active_runs(_get(c.ledger, "runs"), state))
    best = {}
    for run_id, source_id, pass_no, started_at in con.execute(
            "SELECT run_id, source_id, pass_no, started_at FROM main.extraction_run").fetchall():
        key = (source_id, pass_no)
        if key not in best or started_at > best[key][0]:
            best[key] = (started_at, run_id)
    return {r for _, r in best.values()}


def _group(c, pool):
    norm = c.fl.normalize
    groups = {}
    for i, o in pool:
        key = (o.get("source_id"), o.get("message_id"), c.canon(_stated(o)),
               norm(o.get("entity_name")), norm(o.get("attribute")))
        groups.setdefault(key, []).append((i, o))
    out = []
    for members in groups.values():
        by_run = {}
        for _, o in members:
            by_run.setdefault(o.get("run_id"), set()).add(norm(o.get("entity_type")))
        split = any(len(t) > 1 for t in by_run.values())
        parts = {}
        for i, o in members:
            parts.setdefault(norm(o.get("entity_type")) if split else None, []).append((i, o))
        out.extend((p, split) for p in parts.values())
    out.sort(key=lambda s: s[0][0][0])
    return out


def _statement_target(stmt):
    members, split = stmt
    o = members[0][1]
    return {"kind": "statement", "source_id": o.get("source_id"), "message_id": o.get("message_id"),
            "quote": o.get("quote"), "stated_value": _stated(o), "entity_name": o.get("entity_name"),
            "attribute": o.get("attribute"), "entity_type": o.get("entity_type") if split else None}


def _when(v):
    if v is None:
        return "-"
    if isinstance(v, _dt.datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=_dt.timezone.utc)
        return v.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def _statement(c, con, plan):
    norm = c.fl.normalize
    obs = _rows(con, "observation")
    c.ledger = c.fl.read(c.ledger_dir)
    current = _current_runs(c, con)
    live = [(i, o) for i, o in enumerate(obs) if o.get("run_id") in current and o.get("kind") == "attribute"]
    oid = plan["id"]
    if oid is not None:
        if all(o.get("observation_id") != oid for o in obs):
            return _fail(f"no observation {oid}", 1)
        pool = live + [(i, o) for i, o in enumerate(obs)
                       if o.get("observation_id") == oid and (i, o) not in live]
        pool.sort(key=lambda p: p[0])
        stmt = next(s for s in _group(c, pool) if any(o.get("observation_id") == oid for _, o in s[0]))
        return stmt
    name, attr = plan["head"]
    value = plan["value"]
    pool = [(i, o) for i, o in live
            if norm(o.get("entity_name")) == norm(name) and norm(o.get("attribute")) == norm(attr)]
    stmts = _group(c, pool)
    wanted = [s for s in stmts if value is None or c.canon(_stated(s[0][0][1])) != c.canon(value)]
    if len(wanted) == 1:
        return wanted[0]
    if wanted:
        msgs = {}
        for m in _rows(con, "message"):
            msgs.setdefault(m.get("message_id"), m)
        lines = []
        for members, _ in wanted:
            o = members[0][1]
            m = msgs.get(o.get("message_id"), {})
            lines.append(f'{o.get("observation_id")}  {o.get("source_id")}  {_when(m.get("sender"))}  '
                         f'{_when(m.get("sent_at"))}  "{o.get("quote")}"  = {_stated(o)}\n')
        lines.append(f"Name one: factpull correct --id {wanted[0][0][0][1].get('observation_id')} ...\n")
        sys.stdout.write("".join(lines))
        return 1
    if stmts:
        return _fail(f'every statement of {attr} for "{name}" already says {value}', 1)
    names = list(dict.fromkeys(o.get("entity_name") for _, o in live))
    close = difflib.get_close_matches(name, names, n=5, cutoff=0.6)
    msg = f'no statement of {attr} for "{name}"'
    if close:
        msg += "; closest: " + ", ".join(close)
    return _fail(msg, 1)


def _cell_target(c, con, plan):
    table, key, column = plan["table"], plan["key"], plan["column"]
    cell = next((p for p in _rows(con, "factpull_provenance")
                 if p.get("entity") == table and p.get("entity_key") == key and p.get("field") == column), None)
    if cell is None:
        return _fail(f"no cell {column} in row {key} of {table}", 1)
    first = [r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'main' AND table_name = ? "
        "ORDER BY ordinal_position LIMIT 1", [table]).fetchall()]
    if first == [f"{table}_key"]:
        return _fail(f"{table} has no key column, so its rows have no lasting name; "
                     "correct a table with a key column", 1)
    target = {"kind": "cell", "source_id": cell.get("source_id"), "table": table, "row_key": key,
              "column": column, "stated_value": cell.get("quote")}
    return target, f"{table} {key} {column} ({cell.get('quote')})"


def _missing_target(c, con, plan):
    source, mid, quote = plan["source"], plan["message"], plan["quote"]
    convs = {r.get("conversation_id") for r in _rows(con, "conversation") if r.get("source_id") == source}
    if not convs:
        if any(p.get("source_id") == source for p in _rows(con, "factpull_provenance")):
            return _fail(f"{source} is a table; correct a cell of it with "
                         "factpull correct --cell TABLE KEY COLUMN VALUE", 1)
        return _fail(f"{source} is not a source of the last build; "
                     "--missing takes mail, chat, a transcript or a document", 1)
    msgs = [m for m in _rows(con, "message") if m.get("conversation_id") in convs]
    if mid is not None:
        msgs = [m for m in msgs if m.get("message_id") == mid]
        if not msgs:
            return _fail(f"no message {mid} in {source}", 1)
    if not any(_squash(quote) in _squash(m.get("text") or "") for m in msgs):
        return _fail(f'{source} doesn\'t contain "{quote}"; quote its own words', 1)
    target = {"kind": "missing", "source_id": source, "message_id": mid, "quote": quote,
              "entity_type": plan["type"], "entity_name": plan["name"], "attribute": plan["attribute"]}
    return target, f'{source} "{quote}"'


def _withdrawn(rec, at, actor, note):
    out = {k: _get(rec, k) for k in _RECORD_KEYS}
    out.update(action="withdrawn", at=at, actor=actor, note=note)
    return out


def _same_target(c, other, target):
    if target["kind"] != "statement":
        return other == target
    norm = c.fl.normalize
    return (_get(other, "kind") == "statement"
            and _get(other, "source_id") == target["source_id"]
            and _get(other, "message_id") == target["message_id"]
            and c.canon(_get(other, "stated_value")) == c.canon(target["stated_value"])
            and all(norm(_get(other, k)) == norm(target[k]) for k in ("entity_name", "attribute", "entity_type")))


def _withdraw(c, cid, note):
    force = c.cl.in_force(c.cl.read(c.ledger_dir))
    rec = next((r for r in force if _get(r, "correction_id") == cid), None)
    if rec is None:
        return _fail(f"no correction {cid} in force", 1)
    c.cl.append(c.ledger_dir, [_withdrawn(rec, c.now, c.actor, note)])
    sys.stdout.write(f"Withdrew {cid}. The next build uses the statement as stated.\n")
    return 0


def _reopen(c, con, first, cid, value):
    events = _get(c.ledger, "events")
    last = _last_events(events)
    observed = {r["discrepancy_id"]: r.get("observed_values") for r in _rows(con, "discrepancy")}
    stated = c.canon(_stated(first))
    new, lines = [], []
    for kind in c.dd.VALUE_KINDS:
        did = c.dd.discrepancy_id(kind, first.get("claim_key"))
        ev = last.get(did)
        if (_get(ev, "action") == "resolved" and c.canon(_get(ev, "value")) == stated
                and c.canon(value) != stated):
            new.append({"event_id": event_id(did, "reopened", c.now), "at": c.now, "discrepancy_id": did,
                        "action": "reopened", "actor": c.actor, "note": f"corrected: {cid}", "value": None,
                        "fingerprint": _fingerprint(events, did, observed.get(did))})
            lines.append(f"The decision that the value is {_get(ev, 'value')} no longer counts.\n")
    if new:
        c.fl.append(c.ledger_dir, [], [], new)
    return lines


def _correct(c, con, plan):
    form, verb, value, note = plan["form"], plan["verb"], plan.get("value"), plan["note"]
    if form == "withdraw":
        return _withdraw(c, plan["id"], note)
    first = None
    if form == "cell":
        found = _cell_target(c, con, plan)
    elif form == "missing":
        found = _missing_target(c, con, plan)
    else:
        stmt = _statement(c, con, plan)
        if isinstance(stmt, int):
            return stmt
        target = _statement_target(stmt)
        first = stmt[0][0][1]
        found = (target, f'{target["source_id"]} "{target["quote"]}"')
        if verb is None:
            ask = c.ask
            if ask is None and sys.stdin.isatty():
                ask = _ask_stdin
            verb = None if ask is None else _CHOICES.get(str(ask(_QUESTION)).strip())
            if verb is None or (verb != "not_a_fact" and value is None):
                return _fail(_SAY_WHAT, 3)
        if verb == "not_a_fact":
            value = None
    if isinstance(found, int):
        return found
    target, what = found

    force = c.cl.in_force(c.cl.read(c.ledger_dir))
    cid = c.cl.correction_id(target, verb, value, c.actor)
    if any(_get(r, "correction_id") == cid for r in force):
        sys.stdout.write(f"Already recorded: {cid}.\n")
        return 0
    out = [_withdrawn(r, c.now, _get(r, "actor"), _get(r, "note")) for r in force
           if _get(r, "actor") == c.actor and _same_target(c, _get(r, "target"), target)]
    out.append({"correction_id": cid, "at": c.now, "action": "corrected", "actor": c.actor, "note": note,
                "verb": verb, "target": target, "value": value})
    c.cl.append(c.ledger_dir, out)
    shown = value if value is not None else "not a fact"
    lines = [f"Recorded {verb} {cid}: {what} now reads {shown}. The next build applies it.\n"]
    if first is not None:
        lines += _reopen(c, con, first, cid, value)
    sys.stdout.write("".join(lines))
    return 0


_RUN = {"discrepancies": _discrepancies, "resolve": _resolve, "correct": _correct}
