"""Discrepancy task: the `discrepancies`, `resolve` and `correct` verbs."""

import difflib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys
import types
from datetime import datetime, timezone

import duckdb

STATUS_BY_ACTION = {
    "opened": "open",
    "reopened": "open",
    "resolved": "resolved",
    "accepted": "accepted",
    "closed": "closed",
}

DISCREPANCIES_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)
CORRECT_USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)

KIND_ORDER = {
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

QUESTION = (
    "What is wrong with it?\n"
    "  1. The source is wrong\n"
    "  2. Factpull misread the source\n"
    "  3. It isn't a fact at all\n"
    "Choose 1, 2 or 3: "
)
SAY_WHAT = (
    "say what is wrong: --source-wrong VALUE (the source is wrong), --misread VALUE "
    "(Factpull misread it) or --not-a-fact (it isn't a fact at all)"
)
VERB_FLAGS = {"--source-wrong": "source_wrong", "--misread": "misread", "--not-a-fact": "not_a_fact"}
CHOICES = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}
RECORD_KEYS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")


# ---------------------------------------------------------------- helpers


def _g(obj, key):
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rows(con, table, cols="*"):
    cur = con.execute(f'SELECT {cols} FROM main."{table}"')
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _tables(con):
    rows = con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
    ).fetchall()
    return {r[0] for r in rows}


def _canon(ctx, value):
    return ctx.dd.canonical(ctx.fl.normalize(str(value)))


def _stated(o):
    sv = o.get("stated_value")
    return o.get("value") if sv is None else sv


def _state(workspace):
    path = os.path.join(workspace, ".factpull", "state.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def _fingerprint(events, discrepancy_id, observed_values):
    fps = [
        _g(e, "fingerprint")
        for e in events
        if _g(e, "discrepancy_id") == discrepancy_id and _g(e, "fingerprint") is not None
    ]
    if fps:
        return fps[-1]
    return "|".join(str(observed_values).split(" / "))


def _evidence(o):
    return {
        "observation_id": o.get("observation_id"),
        "source_id": o.get("source_id"),
        "message_id": o.get("message_id"),
        "location": o.get("location"),
        "quote": o.get("quote"),
        "confidence": float(o.get("confidence")),
    }


def default_actor():
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id, action, at):
    text = f"{discrepancy_id}|{action}|{at}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- arguments


def _is_option(arg):
    return arg.startswith("-") and not arg[1:2].isdigit()


def _parse(args, flags, valued):
    opts = {}
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in flags or a in valued:
            if a in opts:
                return None
            if a in valued:
                if i + 1 >= len(args):
                    return None
                opts[a] = args[i + 1]
                i += 2
            else:
                opts[a] = True
                i += 1
        elif _is_option(a):
            return None
        else:
            pos.append(a)
            i += 1
    return opts, pos


def _parse_discrepancies(args):
    p = _parse(args, {"--json", "--all"}, {"--kind", "--workspace"})
    if p is None or p[1]:
        return None
    return p[0]


def _parse_resolve(args):
    p = _parse(args, {"--accept", "--reopen"}, {"--value", "--note", "--actor", "--workspace"})
    if p is None:
        return None
    opts, pos = p
    if len(pos) != 1 or sum(k in opts for k in ("--value", "--accept", "--reopen")) != 1:
        return None
    opts["id"] = pos[0]
    return opts


def _parse_correct(args):
    p = _parse(
        args,
        {"--source-wrong", "--misread", "--not-a-fact", "--cell", "--missing"},
        {
            "--note",
            "--actor",
            "--workspace",
            "--id",
            "--type",
            "--source",
            "--quote",
            "--message",
            "--withdraw",
        },
    )
    if p is None:
        return None
    opts, pos = p
    note = opts.get("--note")
    forms = [f for f in ("--id", "--cell", "--missing", "--withdraw") if f in opts]
    verbs = [VERB_FLAGS[f] for f in VERB_FLAGS if f in opts]
    extra = [f for f in ("--type", "--source", "--quote", "--message") if f in opts]
    if note is None or not note.strip() or len(forms) > 1 or len(verbs) > 1:
        return None
    form = forms[0] if forms else "name"
    verb = verbs[0] if verbs else None
    out = {
        "form": form,
        "pos": pos,
        "note": note,
        "actor": opts.get("--actor"),
        "--workspace": opts.get("--workspace"),
        "id": opts.get("--id"),
        "withdraw": opts.get("--withdraw"),
        "type": opts.get("--type"),
        "source": opts.get("--source"),
        "quote": opts.get("--quote"),
        "message": opts.get("--message"),
        "verb": verb,
        "value": None,
    }
    if form == "--missing":
        ok = (
            len(pos) == 3
            and verb is None
            and all(f in opts for f in ("--type", "--source", "--quote"))
            and pos[2].strip() != ""
        )
        if not ok:
            return None
        out["value"] = pos[2].strip()
        return out
    if extra:
        return None
    if form == "--withdraw":
        return out if not pos and verb is None else None
    n = {"name": 2, "--id": 0, "--cell": 3}[form]
    if len(pos) not in (n, n + 1):
        return None
    value = (pos[n].strip() if len(pos) > n else "") or None
    if form == "--cell":
        if verb not in (None, "source_wrong"):
            return None
        verb = "source_wrong"
    if verb in ("source_wrong", "misread") and value is None:
        return None
    if verb == "not_a_fact" and value is not None:
        return None
    out["verb"] = verb
    out["value"] = value
    return out


# ---------------------------------------------------------------- main


def main(argv, *, repo_root=".", now=None, ask=None):
    argv = list(argv)
    usage, parser, handler = _VERBS[argv[0]]
    parsed = parser(argv[1:])
    if parsed is None:
        sys.stderr.write(usage)
        return 3
    cfgm = _load("fp-config", repo_root)
    try:
        workspace = cfgm.find_workspace(parsed.get("--workspace") or os.getcwd())
        config = cfgm.load_config(workspace)
    except cfgm.ConfigError as exc:
        return _fail(str(exc), 3)
    output = _g(config, "output")
    if _g(output, "target") != "duckdb":
        return _fail("discrepancies supports only the duckdb target", 3)
    path = _g(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail(f"no database at {path}; run factpull build first", 1)
    fl = _load("fact-ledger", repo_root)
    cl = _load("correction-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    ctx = types.SimpleNamespace(
        workspace=workspace,
        ledger_dir=os.path.join(workspace, ".factpull", "ledger"),
        path=path,
        fl=fl,
        cl=cl,
        dd=dd,
        now=now if now is not None else _utcnow(),
        ask=ask,
        repo_root=repo_root,
        con=None,
        tables=set(),
    )
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            ctx.con = con
            ctx.tables = _tables(con)
            return handler(ctx, parsed)
        finally:
            con.close()
    except (duckdb.Error, fl.LedgerError) as exc:
        return _fail(re.sub(r"\s*\n\s*", " ", str(exc)).strip(), 1)
    except cl.CorrectionError as exc:
        return _fail(str(exc), 1)


def _no_table(ctx):
    return _fail(
        f"no discrepancies in {ctx.path}; build with conversation or document sources first", 1
    )


# ---------------------------------------------------------------- discrepancies


def _listing_current(ctx):
    state = _state(ctx.workspace)
    if state is not None:
        return state
    latest = {}
    for r in _rows(ctx.con, "extraction_run", "source_id, started_at, content_hash"):
        cur = latest.get(r["source_id"])
        if cur is None or r["started_at"] >= cur["started_at"]:
            latest[r["source_id"]] = r
    return {s: r["content_hash"] for s, r in latest.items()}


def _discrepancies(ctx, opts):
    if "discrepancy" not in ctx.tables:
        return _no_table(ctx)
    disc = _rows(ctx.con, "discrepancy")
    claims = {c["claim_key"]: c for c in _rows(ctx.con, "claim")}
    obs_rows = _rows(ctx.con, "observation")
    obs = {o["observation_id"]: o for o in obs_rows}
    links = {}
    for link in _rows(ctx.con, "discrepancy_observation"):
        links.setdefault(link["discrepancy_id"], []).append(link["observation_id"])
    events = _g(ctx.fl.read(ctx.ledger_dir), "events")
    last = {}
    for e in events:
        last[_g(e, "discrepancy_id")] = _g(e, "action")
    kind_filter = opts.get("--kind")
    show_all = "--all" in opts

    entries = []
    ordered = sorted(
        disc, key=lambda r: (KIND_ORDER.get(r["kind"], len(KIND_ORDER)), r["discrepancy_id"])
    )
    for row in ordered:
        did = row["discrepancy_id"]
        status = STATUS_BY_ACTION[last[did]] if did in last else row["status"]
        if not show_all and status != "open":
            continue
        if kind_filter is not None and row["kind"] != kind_filter:
            continue
        claim = claims.get(row["claim_key"], {})
        opened = row.get("opened_at")
        item = {
            "discrepancy_id": did,
            "kind": row["kind"],
            "status": status,
            "claim_key": row["claim_key"],
            "entity_type": claim.get("entity_type"),
            "entity_name": claim.get("entity_name"),
            "subject": claim.get("subject"),
            "target_name": claim.get("target_name"),
            "current_value": claim.get("current_value"),
            "values": row["observed_values"].split(" / "),
            "source_ids": row["source_ids"].split(", "),
            "suggested_check": row["suggested_check"],
            "opened_at": opened.isoformat() if opened is not None else None,
            "support": int(claim.get("support")),
            "runs": int(claim.get("runs")),
            "evidence": [_evidence(obs[i]) for i in sorted(links.get(did, [])) if i in obs],
        }
        entries.append((item, row["observed_values"]))

    if kind_filter in (None, "uncovered_reading") and ctx.cl.read(ctx.ledger_dir):
        current = _listing_current(ctx)
        for u in ctx.cl.uncovered(ctx.ledger_dir, obs_rows, current, repo_root=ctx.repo_root):
            oid = _g(u, "observation_id")
            o = obs[oid]
            value = str(_g(u, "value"))
            item = {
                "discrepancy_id": f"{_g(u, 'correction_id')}/{oid}",
                "kind": "uncovered_reading",
                "status": "open",
                "claim_key": o.get("claim_key"),
                "entity_type": _g(u, "entity_type"),
                "entity_name": _g(u, "entity_name"),
                "subject": _g(u, "attribute"),
                "target_name": None,
                "current_value": None,
                "values": value.split(" / "),
                "source_ids": [_g(u, "source_id")],
                "suggested_check": _g(u, "message"),
                "opened_at": None,
                "support": 0,
                "runs": 0,
                "evidence": [_evidence(o)],
            }
            entries.append((item, value))

    if "--json" in opts:
        items = [item for item, _ in entries]
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = []
    for item, observed in entries:
        head = (
            f'{item["discrepancy_id"]}  {item["kind"]}  {item["status"]}  '
            f'{item["entity_type"]} "{item["entity_name"]}"'
        )
        if item["subject"] is not None:
            head += f" {item['subject']}"
        lines.append(head)
        lines.append(f"  values: {observed}")
        lines.append(f"  check: {item['suggested_check']}")
        for ev in item["evidence"]:
            where = (
                f"message {ev['message_id']}" if ev["message_id"] is not None else ev["location"]
            )
            lines.append(f'  evidence: {ev["source_id"]} [{where}]: "{ev["quote"]}"')
    n = len(entries)
    tail = f"{n} discrepancy" if n == 1 else f"{n} discrepancies"
    if show_all:
        tail += " (all statuses)"
    lines.append(tail)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# ---------------------------------------------------------------- resolve


def _resolve(ctx, opts):
    if "discrepancy" not in ctx.tables:
        return _no_table(ctx)
    did = opts["id"]
    rows = _rows(ctx.con, "discrepancy")
    row = next((r for r in rows if r["discrepancy_id"] == did), None)
    if row is None:
        return _fail(f"no discrepancy {did}", 1)
    value_kinds = ctx.dd.VALUE_KINDS
    if "--value" in opts:
        claim = next(
            (c for c in _rows(ctx.con, "claim") if c["claim_key"] == row["claim_key"]), None
        )
        is_attr = claim is not None and claim["kind"] == "attribute"
        if row["kind"] not in value_kinds or not is_attr:
            msg = (
                f"--value has no effect on this {row['kind']} discrepancy; "
                "use --accept to confirm it or --reopen to reopen it"
            )
            other = next(
                (
                    r
                    for r in rows
                    if is_attr and r["claim_key"] == row["claim_key"] and r["kind"] in value_kinds
                ),
                None,
            )
            if other is not None:
                msg += f", or set the value on {other['discrepancy_id']} ({other['kind']})"
            return _fail(msg, 3)
        action, value = "resolved", opts["--value"]
    elif "--accept" in opts:
        action, value = "accepted", None
    else:
        action, value = "reopened", None
    events = _g(ctx.fl.read(ctx.ledger_dir), "events")
    actor = opts["--actor"] if "--actor" in opts else default_actor()
    event = {
        "event_id": event_id(did, action, ctx.now),
        "at": ctx.now,
        "discrepancy_id": did,
        "action": action,
        "actor": actor,
        "note": opts.get("--note"),
        "value": value,
        "fingerprint": _fingerprint(events, did, row["observed_values"]),
    }
    ctx.fl.append(ctx.ledger_dir, [], [], [event])
    sys.stdout.write(f"Recorded {action} for {did}. The next build applies it.\n")
    return 0


# ---------------------------------------------------------------- correct


def _current_runs(ctx):
    state = _state(ctx.workspace)
    if state is not None:
        runs = _g(ctx.fl.read(ctx.ledger_dir), "runs")
        return set(ctx.dd.active_runs(runs, state))
    latest = {}
    for r in _rows(ctx.con, "extraction_run", "run_id, source_id, pass_no, started_at"):
        key = (r["source_id"], r["pass_no"])
        if key not in latest or r["started_at"] >= latest[key]["started_at"]:
            latest[key] = r
    return {r["run_id"] for r in latest.values()}


def _statements(ctx, cands):
    norm = ctx.fl.normalize
    groups = {}
    for i, o in enumerate(cands):
        key = (
            o.get("source_id"),
            o.get("message_id"),
            _canon(ctx, _stated(o)),
            norm(o.get("entity_name")),
            norm(o.get("attribute")),
        )
        groups.setdefault(key, []).append((i, o))
    out = []
    for group in groups.values():
        by_run = {}
        for _, o in group:
            by_run.setdefault(o.get("run_id"), set()).add(norm(o.get("entity_type")))
        if any(len(s) > 1 for s in by_run.values()):
            sub = {}
            for i, o in group:
                sub.setdefault(norm(o.get("entity_type")), []).append((i, o))
            out.extend((s, True) for s in sub.values())
        else:
            out.append((group, False))
    out.sort(key=lambda s: s[0][0][0])
    return [([o for _, o in group], split) for group, split in out]


def _sent_at(value):
    if value is None:
        return "-"
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


def _list_statements(ctx, kept):
    messages = {}
    if "message" in ctx.tables:
        for r in _rows(ctx.con, "message", "message_id, sender, sent_at"):
            if r["message_id"] is not None:
                messages.setdefault(str(r["message_id"]), r)
    lines = []
    for group, _ in kept:
        o = group[0]
        m = messages.get(str(o.get("message_id")), {}) if o.get("message_id") is not None else {}
        sender = m.get("sender")
        sender = "-" if sender is None else str(sender)
        lines.append(
            f'{o["observation_id"]}  {o.get("source_id")}  {sender}  {_sent_at(m.get("sent_at"))}  '
            f'"{o.get("quote")}"  = {_stated(o)}'
        )
    lines.append(f"Name one: factpull correct --id {kept[0][0][0]['observation_id']} ...")
    sys.stdout.write("\n".join(lines) + "\n")
    return 1


def _find_statement(ctx, p):
    rows = _rows(ctx.con, "observation")
    current = _current_runs(ctx)
    norm = ctx.fl.normalize

    def live(o):
        return o.get("run_id") in current and o.get("kind") == "attribute"

    def name_attr(o):
        return (norm(o.get("entity_name")), norm(o.get("attribute")))

    if p["form"] == "--id":
        hits = [o for o in rows if str(o["observation_id"]) == p["id"]]
        if not hits:
            return _fail(f"no observation {p['id']}", 1)
        t = hits[0]
        key = name_attr(t)
        cands = [o for o in rows if o is t or (live(o) and name_attr(o) == key)]
        group, split = next(s for s in _statements(ctx, cands) if any(o is t for o in s[0]))
    else:
        name, attribute = p["pos"][0], p["pos"][1]
        key = (norm(name), norm(attribute))
        cands = [o for o in rows if live(o) and name_attr(o) == key]
        stmts = _statements(ctx, cands)
        value = p["value"]
        kept = stmts
        if value is not None:
            wanted = _canon(ctx, value)
            kept = [s for s in stmts if _canon(ctx, _stated(s[0][0])) != wanted]
        if not stmts:
            msg = f'no statement of {attribute} for "{name}"'
            names = list(dict.fromkeys(o["entity_name"] for o in rows if o.get("entity_name") is not None))
            close = difflib.get_close_matches(name, names, n=5, cutoff=0.6)
            if close:
                msg += "; closest: " + ", ".join(close)
            return _fail(msg, 1)
        if not kept:
            return _fail(f'every statement of {attribute} for "{name}" already says {value}', 1)
        if len(kept) > 1:
            return _list_statements(ctx, kept)
        group, split = kept[0]
    o = group[0]
    target = {
        "kind": "statement",
        "source_id": o.get("source_id"),
        "message_id": o.get("message_id"),
        "quote": o.get("quote"),
        "stated_value": _stated(o),
        "entity_name": o.get("entity_name"),
        "attribute": o.get("attribute"),
        "entity_type": o.get("entity_type") if split else None,
    }
    return o, target


def _cell_target(ctx, table, key, column):
    prov = ctx.con.execute(
        "SELECT source_id, quote FROM main.factpull_provenance "
        "WHERE entity = ? AND CAST(entity_key AS VARCHAR) = ? AND field = ?",
        [table, key, column],
    ).fetchall()
    if not prov:
        return _fail(f"no cell {column} in row {key} of {table}", 1)
    first = ctx.con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position LIMIT 1",
        [table],
    ).fetchall()
    if [r[0] for r in first] == [f"{table}_key"]:
        return _fail(
            f"{table} has no key column, so its rows have no lasting name; "
            "correct a table with a key column",
            1,
        )
    return {
        "kind": "cell",
        "source_id": prov[0][0],
        "table": table,
        "row_key": key,
        "column": column,
        "stated_value": prov[0][1],
    }


def _tty_ask(question):
    sys.stdout.write(question)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


def _ask_verb(ctx):
    fn = ctx.ask
    if fn is None and sys.stdin.isatty():
        fn = _tty_ask
    if fn is None:
        return None
    return CHOICES.get(str(fn(QUESTION)).strip())


def _same_target(ctx, a, b):
    if a.get("kind") == b["kind"] == "statement":
        norm = ctx.fl.normalize

        def key(t):
            return (
                t.get("source_id"),
                t.get("message_id"),
                _canon(ctx, t.get("stated_value")),
                norm(t.get("entity_name")),
                norm(t.get("attribute")),
                norm(t.get("entity_type")),
            )

        return key(a) == key(b)
    return a == b


def _withdrawn(record, now, **over):
    rec = {k: _g(record, k) for k in RECORD_KEYS}
    rec["action"] = "withdrawn"
    rec["at"] = now
    rec.update(over)
    return rec


def _reopenings(ctx, target, value, actor, cid, first):
    if first is None:
        return [], []
    events = _g(ctx.fl.read(ctx.ledger_dir), "events")
    last = {}
    for e in events:
        last[_g(e, "discrepancy_id")] = e
    observed = {}
    if "discrepancy" in ctx.tables:
        observed = {r["discrepancy_id"]: r["observed_values"] for r in _rows(ctx.con, "discrepancy")}
    stated = _canon(ctx, target["stated_value"])
    reopen, notes = [], []
    for kind in ctx.dd.VALUE_KINDS:
        did = ctx.dd.discrepancy_id(kind, first["claim_key"])
        ev = last.get(did)
        if ev is None or _g(ev, "action") != "resolved":
            continue
        resolved_value = _g(ev, "value")
        if _canon(ctx, resolved_value) != stated:
            continue
        if value is not None and _canon(ctx, value) == _canon(ctx, resolved_value):
            continue
        reopen.append(
            {
                "event_id": event_id(did, "reopened", ctx.now),
                "at": ctx.now,
                "discrepancy_id": did,
                "action": "reopened",
                "actor": actor,
                "note": f"corrected: {cid}",
                "value": None,
                "fingerprint": _fingerprint(events, did, observed.get(did, "")),
            }
        )
        notes.append(f"The decision that the value is {resolved_value} no longer counts.\n")
    return reopen, notes


def _record(ctx, target, verb, value, actor, note, first):
    cl = ctx.cl
    force = cl.in_force(cl.read(ctx.ledger_dir))
    cid = cl.correction_id(target, verb, value, actor)
    if any(_g(r, "correction_id") == cid for r in force):
        sys.stdout.write(f"Already recorded: {cid}.\n")
        return 0
    reopen, notes = _reopenings(ctx, target, value, actor, cid, first)
    records = [
        _withdrawn(r, ctx.now)
        for r in force
        if _g(r, "actor") == actor and _same_target(ctx, _g(r, "target"), target)
    ]
    records.append(
        {
            "correction_id": cid,
            "at": ctx.now,
            "action": "corrected",
            "actor": actor,
            "note": note,
            "verb": verb,
            "target": target,
            "value": value,
        }
    )
    cl.append(ctx.ledger_dir, records)
    if reopen:
        ctx.fl.append(ctx.ledger_dir, [], [], reopen)
    if target["kind"] == "cell":
        what = f'{target["table"]} {target["row_key"]} {target["column"]} ({target["stated_value"]})'
    else:
        what = f'{target["source_id"]} "{target["quote"]}"'
    shown = value if value is not None else "not a fact"
    sys.stdout.write(
        f"Recorded {verb} {cid}: {what} now reads {shown}. The next build applies it.\n"
        + "".join(notes)
    )
    return 0


def _withdraw(ctx, p, actor):
    cl = ctx.cl
    wid = p["withdraw"]
    force = cl.in_force(cl.read(ctx.ledger_dir))
    record = next((r for r in force if _g(r, "correction_id") == wid), None)
    if record is None:
        return _fail(f"no correction {wid} in force", 1)
    cl.append(ctx.ledger_dir, [_withdrawn(record, ctx.now, actor=actor, note=p["note"])])
    sys.stdout.write(f"Withdrew {wid}. The next build uses the statement as stated.\n")
    return 0


def _correct(ctx, p):
    actor = p["actor"] if p["actor"] is not None else default_actor()
    if p["form"] == "--withdraw":
        return _withdraw(ctx, p, actor)
    verb, value = p["verb"], p["value"]
    first = None
    if p["form"] == "--missing":
        target = {
            "kind": "missing",
            "source_id": p["source"],
            "message_id": p["message"],
            "quote": p["quote"],
            "entity_type": p["type"],
            "entity_name": p["pos"][0],
            "attribute": p["pos"][1],
        }
        verb = "missing"
    elif p["form"] == "--cell":
        target = _cell_target(ctx, p["pos"][0], p["pos"][1], p["pos"][2])
        if isinstance(target, int):
            return target
    else:
        found = _find_statement(ctx, p)
        if isinstance(found, int):
            return found
        first, target = found
        if verb is None:
            verb = _ask_verb(ctx)
            if verb is None or (verb != "not_a_fact" and value is None):
                return _fail(SAY_WHAT, 3)
        if verb == "not_a_fact":
            value = None
    return _record(ctx, target, verb, value, actor, p["note"], first)


_VERBS = {
    "discrepancies": (DISCREPANCIES_USAGE, _parse_discrepancies, _discrepancies),
    "resolve": (RESOLVE_USAGE, _parse_resolve, _resolve),
    "correct": (CORRECT_USAGE, _parse_correct, _correct),
}
