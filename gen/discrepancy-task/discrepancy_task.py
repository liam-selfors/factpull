"""The `discrepancies`, `resolve` and `correct` verbs."""

import datetime
import difflib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys
import time

import duckdb

STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved",
                    "accepted": "accepted", "closed": "closed"}

_VALUE_KINDS = ("value_conflict", "superseded", "low_support")
_KIND_ORDER = {k: i for i, k in enumerate(
    ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source"))}

_USAGE_DISCREPANCIES = ("factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] "
                        "[--workspace DIR]\n")
_USAGE_RESOLVE = ("factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
                  "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n")
_USAGE_CORRECT = ("factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
                  "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
                  "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE "
                  "--type TYPE --source SOURCE --quote QUOTE [--message ID] --note NOTE | "
                  "factpull correct --withdraw CORRECTION_ID --note NOTE\n")

_QUESTION = ("What is wrong with it?\n  1. The source is wrong\n  2. Factpull misread the source\n"
             "  3. It isn't a fact at all\nChoose 1, 2 or 3: ")
_ANSWERS = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}
_SAY_WHAT = ("say what is wrong: --source-wrong VALUE (the source is wrong), --misread VALUE "
             "(Factpull misread it) or --not-a-fact (it isn't a fact at all)")
_VERB_FLAGS = {"--source-wrong": "source_wrong", "--misread": "misread", "--not-a-fact": "not_a_fact"}


class _Fail(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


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
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def default_actor() -> str:
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id: str, action: str, at: str) -> str:
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def _parse(args, flags, valued):
    opts = {}
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            if a in opts:
                return None
            if a in flags:
                opts[a] = True
                i += 1
            elif a in valued:
                if i + 1 >= len(args):
                    return None
                opts[a] = args[i + 1]
                i += 2
            else:
                return None
        else:
            pos.append(a)
            i += 1
    return opts, pos


def _parse_discrepancies(args):
    parsed = _parse(args, {"--json", "--all"}, {"--kind", "--workspace"})
    if parsed is None or parsed[1]:
        return None
    return parsed


def _parse_resolve(args):
    parsed = _parse(args, {"--accept", "--reopen"}, {"--value", "--note", "--actor", "--workspace"})
    if parsed is None:
        return None
    opts, pos = parsed
    if len(pos) != 1 or sum(k in opts for k in ("--value", "--accept", "--reopen")) != 1:
        return None
    return parsed


def _parse_correct(args):
    parsed = _parse(args, {"--cell", "--missing", "--source-wrong", "--misread", "--not-a-fact"},
                    {"--id", "--withdraw", "--note", "--actor", "--workspace",
                     "--type", "--source", "--quote", "--message"})
    if parsed is None:
        return None
    opts, pos = parsed
    forms = [k for k in ("--id", "--cell", "--missing", "--withdraw") if k in opts]
    verbs = [k for k in _VERB_FLAGS if k in opts]
    if len(forms) > 1 or len(verbs) > 1 or "--note" not in opts:
        return None
    form = forms[0] if forms else None
    verb = verbs[0] if verbs else None
    missing_opts = [k for k in ("--type", "--source", "--quote", "--message") if k in opts]
    n = len(pos)
    if form == "--withdraw":
        ok = n == 0 and verb is None and not missing_opts
    elif form == "--missing":
        ok = n == 3 and verb is None and all(k in opts for k in ("--type", "--source", "--quote"))
    else:
        lo, hi = {None: (2, 3), "--id": (0, 1), "--cell": (3, 4)}[form]
        has_value = n == hi
        ok = not missing_opts and lo <= n <= hi
        if verb in ("--source-wrong", "--misread"):
            ok = ok and has_value
        if verb == "--not-a-fact":
            ok = ok and not has_value
        if form == "--cell":
            ok = ok and verb in (None, "--source-wrong") and has_value
    return parsed if ok else None


def _rows(con, sql, params=()):
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _tables(con):
    return {r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}


def _connect(cfg):
    out = _get(cfg, "output")
    if _get(out, "target") != "duckdb":
        raise _Fail("discrepancies supports only the duckdb target", 3)
    path = _get(out, "duckdb_path")
    if not os.path.isfile(path):
        raise _Fail(f"no database at {path}; run factpull build first", 1)
    return duckdb.connect(path, read_only=True), path


def _require_discrepancies(con, path):
    if "discrepancy" not in _tables(con):
        raise _Fail(f"no discrepancies in {path}; build with conversation or document sources first", 1)


def _last_actions(events):
    last = {}
    for e in events:
        last[_get(e, "discrepancy_id")] = _get(e, "action")
    return last


def _list(con, opts, events):
    last = _last_actions(events)
    rows = _rows(con, """
        SELECT d.discrepancy_id, d.kind, d.status, d.claim_key, c.entity_type, c.entity_name, c.subject,
               c.target_name, c.current_value, d.observed_values, d.source_ids, d.suggested_check,
               d.opened_at, c.support, c.runs
        FROM main.discrepancy d LEFT JOIN main.claim c ON c.claim_key = d.claim_key""")
    listed = []
    for r in rows:
        did = r["discrepancy_id"]
        r["status"] = STATUS_BY_ACTION[last[did]] if did in last else r["status"]
        if "--all" not in opts and r["status"] != "open":
            continue
        if "--kind" in opts and r["kind"] != opts["--kind"]:
            continue
        listed.append(r)
    listed.sort(key=lambda r: (_KIND_ORDER.get(r["kind"], len(_KIND_ORDER)), r["discrepancy_id"]))
    evidence = {}
    for e in _rows(con, """
            SELECT x.discrepancy_id, o.observation_id, o.source_id, o.message_id, o.location, o.quote,
                   o.confidence
            FROM main.discrepancy_observation x JOIN main.observation o ON o.observation_id = x.observation_id
            ORDER BY o.observation_id"""):
        evidence.setdefault(e.pop("discrepancy_id"), []).append(
            {"observation_id": e["observation_id"], "source_id": e["source_id"],
             "message_id": e["message_id"], "location": e["location"], "quote": e["quote"],
             "confidence": float(e["confidence"])})
    if "--json" in opts:
        items = []
        for r in listed:
            items.append({
                "discrepancy_id": r["discrepancy_id"], "kind": r["kind"], "status": r["status"],
                "claim_key": r["claim_key"], "entity_type": r["entity_type"],
                "entity_name": r["entity_name"], "subject": r["subject"], "target_name": r["target_name"],
                "current_value": r["current_value"], "values": r["observed_values"].split(" / "),
                "source_ids": r["source_ids"].split(", "), "suggested_check": r["suggested_check"],
                "opened_at": r["opened_at"].isoformat() if r["opened_at"] is not None else None,
                "support": int(r["support"]) if r["support"] is not None else None,
                "runs": int(r["runs"]) if r["runs"] is not None else None,
                "evidence": evidence.get(r["discrepancy_id"], []),
            })
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0
    lines = []
    for r in listed:
        head = f'{r["discrepancy_id"]}  {r["kind"]}  {r["status"]}  {r["entity_type"]} "{r["entity_name"]}"'
        if r["subject"] is not None:
            head += f' {r["subject"]}'
        lines.append(head)
        lines.append(f'  values: {r["observed_values"]}')
        lines.append(f'  check: {r["suggested_check"]}')
        for e in evidence.get(r["discrepancy_id"], []):
            where = f'message {e["message_id"]}' if e["message_id"] is not None else e["location"]
            lines.append(f'  evidence: {e["source_id"]} [{where}]: "{e["quote"]}"')
    n = len(listed)
    tail = f"{n} discrepancy" if n == 1 else f"{n} discrepancies"
    if "--all" in opts:
        tail += " (all statuses)"
    lines.append(tail)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _resolve(con, opts, pos, fl, ledger_dir, now):
    did = pos[0]
    rows = _rows(con, "SELECT discrepancy_id, kind, claim_key, observed_values FROM main.discrepancy")
    row = next((r for r in rows if r["discrepancy_id"] == did), None)
    if row is None:
        raise _Fail(f"no discrepancy {did}", 1)
    if "--value" in opts:
        claim = _rows(con, "SELECT kind FROM main.claim WHERE claim_key = ?", [row["claim_key"]])
        is_attr = bool(claim) and claim[0]["kind"] == "attribute"
        if row["kind"] not in _VALUE_KINDS or not is_attr:
            msg = (f"--value has no effect on this {row['kind']} discrepancy; "
                   "use --accept to confirm it or --reopen to reopen it")
            other = next((r for r in rows if is_attr and r["claim_key"] == row["claim_key"]
                          and r["kind"] in _VALUE_KINDS), None)
            if other is not None:
                msg += f", or set the value on {other['discrepancy_id']} ({other['kind']})"
            raise _Fail(msg, 3)
        action, value = "resolved", opts["--value"]
    else:
        action, value = ("accepted" if "--accept" in opts else "reopened"), None
    events = _get(fl.read(ledger_dir), "events")
    fingerprint = "|".join(row["observed_values"].split(" / "))
    for e in events:
        if _get(e, "discrepancy_id") == did and _get(e, "fingerprint") is not None:
            fingerprint = _get(e, "fingerprint")
    event = {
        "event_id": event_id(did, action, now),
        "at": now,
        "discrepancy_id": did,
        "action": action,
        "actor": opts["--actor"] if "--actor" in opts else default_actor(),
        "note": opts.get("--note"),
        "value": value,
        "fingerprint": fingerprint,
    }
    fl.append(ledger_dir, [], [], [event])
    sys.stdout.write(f"Recorded {action} for {did}. The next build applies it.\n")
    return 0


def _when(v):
    if v is None:
        return "-"
    if isinstance(v, datetime.datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=datetime.timezone.utc)
        return v.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def _statement(o):
    target = {"kind": "statement", "source_id": o["source_id"], "claim_id": o["claim_id"],
              "message_id": o["message_id"], "stated_value": o["value"], "quote": o["quote"]}
    return target, f'{o["source_id"]} "{o["quote"]}"'


def _ask_tty(question):
    sys.stdout.write(question)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


def _find_target(con, opts, pos, fl, canon):
    """Return (target, what, value, verb) or an int exit code after printing."""
    if "--cell" in opts:
        table, key, column, value = pos
        cells = _rows(con, "SELECT source_id, quote FROM main.factpull_provenance "
                           "WHERE entity = ? AND entity_key = ? AND field = ?", [table, key, column])
        if not cells:
            raise _Fail(f"no cell {column} in row {key} of {table}", 1)
        first = con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'main' "
                            "AND table_name = ? ORDER BY ordinal_position LIMIT 1", [table]).fetchall()
        if first and first[0][0] == f"{table}_key":
            raise _Fail(f"{table} has no key column, so its rows have no lasting name; "
                        "correct a table with a key column", 1)
        stated = cells[0]["quote"]
        target = {"kind": "cell", "source_id": cells[0]["source_id"], "table": table, "row_key": key,
                  "column": column, "stated_value": stated}
        return target, f"{table} {key} {column} ({stated})", value, "source_wrong"
    verb = next((v for k, v in _VERB_FLAGS.items() if k in opts), None)
    if "--id" in opts:
        oid = opts["--id"]
        value = pos[0] if pos else None
        found = _rows(con, "SELECT * FROM main.observation WHERE observation_id = ?", [oid])
        if not found:
            raise _Fail(f"no observation {oid}", 1)
        target, what = _statement(found[0])
        return target, what, value, verb
    name, attribute = pos[0], pos[1]
    value = pos[2] if len(pos) > 2 else None
    obs = _rows(con, "SELECT * FROM main.observation")
    latest = {}
    for r in _rows(con, "SELECT run_id, source_id, pass_no, started_at FROM main.extraction_run"):
        k = (r["source_id"], r["pass_no"])
        if k not in latest or r["started_at"] >= latest[k]["started_at"]:
            latest[k] = r
    current = {r["run_id"] for r in latest.values()}
    nn, na = fl.normalize(name), fl.normalize(attribute)
    groups = {}
    for o in obs:
        if o["run_id"] in current and fl.normalize(o["entity_name"]) == nn \
                and fl.normalize(o["attribute"]) == na:
            key = (o["source_id"], o["claim_id"], o["message_id"], canon(o["value"]), o["quote"])
            groups.setdefault(key, o)
    wanted = canon(value) if value is not None else None
    kept = [o for k, o in groups.items() if wanted is None or k[3] != wanted]
    if not kept:
        if groups:
            raise _Fail(f'every statement of {attribute} for "{name}" already says {value}', 1)
        names = list(dict.fromkeys(o["entity_name"] for o in obs))
        close = difflib.get_close_matches(name, names, n=5, cutoff=0.6)
        msg = f'no statement of {attribute} for "{name}"'
        if close:
            msg += "; closest: " + ", ".join(close)
        raise _Fail(msg, 1)
    if len(kept) > 1:
        messages = {}
        if "message" in _tables(con):
            for m in _rows(con, "SELECT message_id, sender, sent_at FROM main.message"):
                messages.setdefault(m["message_id"], m)
        lines = []
        for o in kept:
            m = messages.get(o["message_id"], {}) if o["message_id"] is not None else {}
            sender = m.get("sender")
            sender = "-" if sender is None else str(sender)
            lines.append(f'{o["observation_id"]}  {o["source_id"]}  {sender}  {_when(m.get("sent_at"))}  '
                         f'"{o["quote"]}"  = {o["value"]}')
        lines.append(f"Name one: factpull correct --id {kept[0]['observation_id']} ...")
        sys.stdout.write("\n".join(lines) + "\n")
        return 1
    target, what = _statement(kept[0])
    return target, what, value, verb


def _correct(opts, pos, cfg, ledger_dir, now, ask, fl, cl, dd):
    actor = opts["--actor"] if "--actor" in opts else default_actor()
    note = opts["--note"]

    def canon(v):
        return dd.canonical(fl.normalize(v))

    if "--withdraw" in opts:
        cid = opts["--withdraw"]
        last = next((r for r in cl.in_force(cl.read(ledger_dir)) if _get(r, "correction_id") == cid), None)
        if last is None:
            raise _Fail(f"no correction {cid} in force", 1)
        record = dict(last)
        record.update(action="withdrawn", at=now, actor=actor, note=note)
        cl.append(ledger_dir, [record])
        sys.stdout.write(f"Withdrew {cid}. The next build uses the statement as stated.\n")
        return 0
    if "--missing" in opts:
        name, attribute, value = pos
        target = {"kind": "missing", "source_id": opts["--source"], "message_id": opts.get("--message"),
                  "quote": opts["--quote"], "entity_type": opts["--type"], "entity_name": name,
                  "attribute": attribute}
        what = f'{target["source_id"]} "{target["quote"]}"'
        verb = "missing"
    else:
        con, _path = _connect(cfg)
        try:
            found = _find_target(con, opts, pos, fl, canon)
        finally:
            con.close()
        if isinstance(found, int):
            return found
        target, what, value, verb = found
        if verb is None:
            if ask is None and sys.stdin.isatty():
                ask = _ask_tty
            verb = _ANSWERS.get(ask(_QUESTION) if ask is not None else None)
            if verb is None:
                raise _Fail(_SAY_WHAT, 3)
            if verb != "not_a_fact" and value is None:
                sys.stderr.write(_USAGE_CORRECT)
                return 3
    recorded = None if verb == "not_a_fact" else canon(value)
    force = cl.in_force(cl.read(ledger_dir))
    cid = cl.correction_id(target, verb, recorded, actor)
    if any(_get(r, "correction_id") == cid for r in force):
        sys.stdout.write(f"Already recorded: {cid}.\n")
        return 0
    withdrawals = []
    for r in force:
        if _get(r, "actor") == actor and _get(r, "target") == target:
            w = dict(r)
            w.update(action="withdrawn", at=now)
            withdrawals.append(w)
    record = {"correction_id": cid, "at": now, "action": "corrected", "actor": actor, "note": note,
              "verb": verb, "target": target, "value": recorded}
    cl.append(ledger_dir, withdrawals + [record])
    shown = recorded if recorded is not None else "not a fact"
    sys.stdout.write(f"Recorded {verb} {cid}: {what} now reads {shown}. The next build applies it.\n")
    return 0


def main(argv, *, repo_root=".", now=None, ask=None) -> int:
    verb = argv[0] if argv else ""
    rest = list(argv[1:])
    if verb == "resolve":
        parsed, usage = _parse_resolve(rest), _USAGE_RESOLVE
    elif verb == "correct":
        parsed, usage = _parse_correct(rest), _USAGE_CORRECT
    else:
        parsed = _parse_discrepancies(rest) if verb == "discrepancies" else None
        usage = _USAGE_DISCREPANCIES
    if parsed is None:
        sys.stderr.write(usage)
        return 3
    opts, pos = parsed
    if now is None:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    fpc = _load("fp-config", repo_root)
    fl = _load("fact-ledger", repo_root)
    cl = dd = None
    correction_errors = ()
    if verb == "correct":
        cl = _load("correction-ledger", repo_root)
        dd = _load("discrepancy-detector", repo_root)
        correction_errors = (cl.CorrectionError,)
    try:
        workspace = fpc.find_workspace(opts.get("--workspace") or os.getcwd())
        cfg = fpc.load_config(workspace)
        ledger_dir = os.path.join(workspace, ".factpull", "ledger")
        if verb == "correct":
            return _correct(opts, pos, cfg, ledger_dir, now, ask, fl, cl, dd)
        con, path = _connect(cfg)
        try:
            _require_discrepancies(con, path)
            if verb == "resolve":
                return _resolve(con, opts, pos, fl, ledger_dir, now)
            return _list(con, opts, _get(fl.read(ledger_dir), "events"))
        finally:
            con.close()
    except _Fail as f:
        sys.stderr.write(f"factpull: {f.message}\n")
        return f.code
    except fpc.ConfigError as e:
        sys.stderr.write(f"factpull: {e}\n")
        return 3
    except correction_errors as e:
        sys.stderr.write(f"factpull: {e}\n")
        return 1
    except (duckdb.Error, fl.LedgerError) as e:
        sys.stderr.write("factpull: " + re.sub(r"\s*\n\s*", " ", str(e)).strip() + "\n")
        return 1
