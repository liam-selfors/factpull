"""The `discrepancies`, `resolve` and `correct` verbs of Factpull."""

import difflib
import getpass
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timezone

import duckdb

STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted",
                    "closed": "closed"}

KIND_ORDER = {k: i for i, k in enumerate(
    ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source"))}

USAGE_DISCREPANCIES = "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
USAGE_RESOLVE = ("factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] "
                 "[--actor ACTOR] [--workspace DIR]\n")
USAGE_CORRECT = ("factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
                 "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | "
                 "factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE | "
                 "factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
                 "[--message ID] --note NOTE | factpull correct --withdraw CORRECTION_ID --note NOTE\n")

QUESTION = ("What is wrong with it?\n  1. The source is wrong\n  2. Factpull misread the source\n"
            "  3. It isn't a fact at all\nChoose 1, 2 or 3: ")
ANSWERS = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}

_DISC_OPTS = {"--json": 0, "--all": 0, "--kind": 1, "--workspace": 1}
_RESOLVE_OPTS = {"--value": 1, "--accept": 0, "--reopen": 0, "--note": 1, "--actor": 1, "--workspace": 1}
_CORRECT_OPTS = {"--note": 1, "--actor": 1, "--workspace": 1, "--id": 1, "--cell": 4, "--missing": 3,
                 "--type": 1, "--source": 1, "--quote": 1, "--message": 1, "--withdraw": 1,
                 "--source-wrong": 0, "--misread": 0, "--not-a-fact": 0}
_FORMS = ("--id", "--cell", "--missing", "--withdraw")
_EXTRAS = ("--type", "--source", "--quote", "--message")
_VERB_FLAGS = {"--source-wrong": "source_wrong", "--misread": "misread", "--not-a-fact": "not_a_fact"}


# ---------------------------------------------------------------- helpers

def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root() or "", "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _fail(message, code):
    sys.stderr.write("factpull: " + message + "\n")
    return code


def _usage(text):
    sys.stderr.write(text)
    return 3


def _clean(text):
    return re.sub(r"\s*\n\s*", " ", text).strip()


def _blank(text):
    return text is None or not text.strip()


def _squash(text):
    return re.sub(r"\s+", " ", text).casefold()


def default_actor():
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id, action, at):
    return hashlib.sha256((discrepancy_id + "|" + action + "|" + at).encode("utf-8")).hexdigest()[:16]


def _last_events(events):
    last = {}
    for e in events:
        last[_get(e, "discrepancy_id")] = e
    return last


def _fingerprint(events, discrepancy_id, row):
    found = None
    for e in events:
        if _get(e, "discrepancy_id") == discrepancy_id and _get(e, "fingerprint") is not None:
            found = _get(e, "fingerprint")
    if found is not None:
        return found
    return "|".join(row["observed_values"].split(" / ")) if row is not None else None


class _Db:
    def __init__(self, con):
        self.con = con
        self.tables = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}

    def columns(self, name):
        return [r[0] for r in self.con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = 'main' "
            "AND table_name = ? ORDER BY ordinal_position", [name]).fetchall()]

    def rows(self, name, columns=None):
        if name not in self.tables:
            return []
        cols = "*" if columns is None else ", ".join('"%s"' % c for c in columns)
        cur = self.con.execute('SELECT %s FROM main."%s"' % (cols, name))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def _state(workspace):
    path = os.path.join(workspace, ".factpull", "state.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def _current_hashes(workspace, db):
    state = _state(workspace)
    if state is not None:
        return state
    latest = {}
    for r in db.rows("extraction_run"):
        s = r.get("source_id")
        if s not in latest or r.get("started_at") > latest[s].get("started_at"):
            latest[s] = r
    return {s: r.get("content_hash") for s, r in latest.items()}


def _current_runs(workspace, db, ledger_dir, fl, det):
    state = _state(workspace)
    if state is not None:
        return det.active_runs(_get(fl.read(ledger_dir), "runs"), state)
    latest = {}
    for r in db.rows("extraction_run", ["run_id", "source_id", "pass_no", "started_at"]):
        k = (r["source_id"], r["pass_no"])
        if k not in latest or r["started_at"] > latest[k]["started_at"]:
            latest[k] = r
    return {r["run_id"] for r in latest.values()}


def _stated(o):
    v = o.get("stated_value")
    return o.get("value") if v is None else v


# ---------------------------------------------------------------- arguments

def _parse(args, spec):
    opts, pos = {}, []
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            if a not in spec or a in opts:
                return None
            n = spec[a]
            if i + n > len(args) - 1:
                return None
            opts[a] = args[i + 1:i + 1 + n]
            i += 1 + n
        else:
            pos.append(a)
            i += 1
    return opts, pos


def _one(opts, key):
    return opts[key][0] if key in opts else None


def _parse_discrepancies(args):
    parsed = _parse(args, _DISC_OPTS)
    if parsed is None or parsed[1]:
        return _usage(USAGE_DISCREPANCIES)
    opts = parsed[0]
    return {"json": "--json" in opts, "all": "--all" in opts, "kind": _one(opts, "--kind"),
            "workspace": _one(opts, "--workspace")}


def _parse_resolve(args):
    parsed = _parse(args, _RESOLVE_OPTS)
    if parsed is None:
        return _usage(USAGE_RESOLVE)
    opts, pos = parsed
    chosen = [k for k in ("--value", "--accept", "--reopen") if k in opts]
    if len(pos) != 1 or len(chosen) != 1:
        return _usage(USAGE_RESOLVE)
    return {"id": pos[0], "choice": chosen[0], "value": _one(opts, "--value"), "note": _one(opts, "--note"),
            "actor": _one(opts, "--actor"), "workspace": _one(opts, "--workspace")}


def _verb_fits(verb, value):
    if verb is None:
        return True
    if verb == "not_a_fact":
        return value is None
    return value is not None


def _parse_correct(args):
    parsed = _parse(args, _CORRECT_OPTS)
    if parsed is None:
        return _usage(USAGE_CORRECT)
    opts, pos = parsed
    note = _one(opts, "--note")
    forms = [k for k in _FORMS if k in opts]
    verbs = [v for k, v in _VERB_FLAGS.items() if k in opts]
    extras = [k for k in _EXTRAS if k in opts]
    if _blank(note) or len(forms) > 1 or len(verbs) > 1:
        return _usage(USAGE_CORRECT)
    form = forms[0] if forms else None
    verb = verbs[0] if verbs else None
    value = None
    if form == "--withdraw":
        ok = not pos and verb is None and not extras
    elif form == "--missing":
        value = opts["--missing"][2]
        ok = (not pos and verb is None and all(k in opts for k in ("--type", "--source", "--quote"))
              and not _blank(value))
    elif form == "--cell":
        value = opts["--cell"][3]
        ok = not pos and not extras and not _blank(value)
    else:
        if form == "--id":
            ok = len(pos) <= 1
            rest = pos
        else:
            ok = len(pos) in (2, 3)
            rest = pos[2:]
        value = rest[0] if rest and not _blank(rest[0]) else None
        ok = ok and not extras and _verb_fits(verb, value)
    if not ok:
        return _usage(USAGE_CORRECT)
    if form == "--cell" and verb not in (None, "source_wrong"):
        return _fail("a table cell is corrected as wrong in the source: "
                     "factpull correct --cell TABLE KEY COLUMN VALUE --note NOTE", 3)
    return {"form": form, "verb": verb, "value": value, "pos": pos, "note": note,
            "actor": _one(opts, "--actor"), "workspace": _one(opts, "--workspace"),
            "id": _one(opts, "--id"), "cell": opts.get("--cell"), "missing": opts.get("--missing"),
            "type": _one(opts, "--type"), "source": _one(opts, "--source"), "quote": _one(opts, "--quote"),
            "message": _one(opts, "--message"), "withdraw": _one(opts, "--withdraw")}


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=".", now=None, ask=None):
    verb, args = argv[0], list(argv[1:])
    if verb == "resolve":
        p = _parse_resolve(args)
    elif verb == "correct":
        p = _parse_correct(args)
    else:
        p = _parse_discrepancies(args)
    if isinstance(p, int):
        return p

    fp = _load("fp-config", repo_root)
    fl = _load("fact-ledger", repo_root)
    cl = _load("correction-ledger", repo_root)
    det = _load("discrepancy-detector", repo_root)
    deps = {"fl": fl, "cl": cl, "det": det}

    try:
        workspace = fp.find_workspace(p["workspace"] or os.getcwd())
        config = fp.load_config(workspace)
    except fp.ConfigError as e:
        return _fail(str(e), 3)
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail("no database at %s; run factpull build first" % path, 1)
    if now is None:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ledger_dir = os.path.join(workspace, ".factpull", "ledger")

    try:
        con = duckdb.connect(path, read_only=True)
        try:
            db = _Db(con)
            if verb != "correct" and "discrepancy" not in db.tables:
                return _fail("no discrepancies in %s; build with conversation or document sources first" % path, 1)
            if verb == "resolve":
                return _resolve(p, db, ledger_dir, now, deps)
            if verb == "correct":
                return _correct(p, db, workspace, ledger_dir, now, ask, deps)
            return _discrepancies(p, db, workspace, ledger_dir, deps, repo_root)
        finally:
            con.close()
    except (duckdb.Error, fl.LedgerError) as e:
        return _fail(_clean(str(e)), 1)
    except cl.CorrectionError as e:
        return _fail(str(e), 1)


# ---------------------------------------------------------------- discrepancies

def _evidence(ids, obs_by_id):
    out, seen = [], set()
    for oid in ids:
        o = obs_by_id.get(oid, {})
        conf = o.get("confidence")
        item = {"observation_id": oid, "source_id": o.get("source_id"), "message_id": o.get("message_id"),
                "location": o.get("location"), "quote": o.get("quote"),
                "confidence": None if conf is None else float(conf), "entered_by": o.get("entered_by")}
        key = (item["source_id"], item["message_id"], item["quote"], item["entered_by"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _discrepancies(p, db, workspace, ledger_dir, deps, repo_root):
    fl, cl = deps["fl"], deps["cl"]
    last = _last_events(_get(fl.read(ledger_dir), "events"))
    claims = {c.get("claim_key"): c for c in db.rows("claim")}
    obs_rows = db.rows("observation")
    obs_by_id = {o.get("observation_id"): o for o in obs_rows}
    dobs = {}
    for r in db.rows("discrepancy_observation"):
        dobs.setdefault(r["discrepancy_id"], []).append(r["observation_id"])

    listed = []
    for row in db.rows("discrepancy"):
        ev = last.get(row["discrepancy_id"])
        status = STATUS_BY_ACTION[_get(ev, "action")] if ev is not None else row["status"]
        if not p["all"] and status != "open":
            continue
        if p["kind"] is not None and row["kind"] != p["kind"]:
            continue
        claim = claims.get(row["claim_key"], {})
        opened = row.get("opened_at")
        item = {"discrepancy_id": row["discrepancy_id"], "kind": row["kind"], "status": status,
                "claim_key": row["claim_key"], "entity_type": claim.get("entity_type"),
                "entity_name": claim.get("entity_name"), "subject": claim.get("subject"),
                "target_name": claim.get("target_name"), "current_value": claim.get("current_value"),
                "values": row["observed_values"].split(" / "), "source_ids": row["source_ids"].split(", "),
                "suggested_check": row["suggested_check"],
                "opened_at": None if opened is None else opened.isoformat(),
                "support": int(claim.get("support") or 0), "runs": int(claim.get("runs") or 0),
                "evidence": _evidence(sorted(dobs.get(row["discrepancy_id"], [])), obs_by_id)}
        listed.append((item, row["observed_values"]))
    listed.sort(key=lambda t: (KIND_ORDER.get(t[0]["kind"], len(KIND_ORDER)), t[0]["discrepancy_id"]))

    if p["kind"] in (None, "uncovered_reading") and cl.read(ledger_dir):
        current = _current_hashes(workspace, db)
        for u in cl.uncovered(ledger_dir, obs_rows, current, repo_root=repo_root):
            oid = _get(u, "observation_id")
            o = obs_by_id.get(oid, {})
            value = str(_get(u, "value"))
            item = {"discrepancy_id": "%s/%s" % (_get(u, "correction_id"), oid), "kind": "uncovered_reading",
                    "status": "open", "claim_key": o.get("claim_key"), "entity_type": _get(u, "entity_type"),
                    "entity_name": _get(u, "entity_name"), "subject": _get(u, "attribute"),
                    "target_name": None, "current_value": None, "values": value.split(" / "),
                    "source_ids": [_get(u, "source_id")], "suggested_check": _get(u, "message"),
                    "opened_at": None, "support": 0, "runs": 0, "evidence": _evidence([oid], obs_by_id)}
            listed.append((item, value))

    if p["json"]:
        sys.stdout.write(json.dumps([t[0] for t in listed], ensure_ascii=False, indent=2) + "\n")
        return 0
    lines = []
    for item, observed in listed:
        first = '%s  %s  %s  %s "%s"' % (item["discrepancy_id"], item["kind"], item["status"],
                                        item["entity_type"], item["entity_name"])
        if item["subject"] is not None:
            first += " %s" % item["subject"]
        lines.append(first)
        lines.append("  values: %s" % observed)
        lines.append("  check: %s" % item["suggested_check"])
        for e in item["evidence"]:
            where = "message %s" % e["message_id"] if e["message_id"] is not None else e["location"]
            line = '  evidence: %s [%s]: "%s"' % (e["source_id"], where, e["quote"])
            if e["entered_by"] is not None:
                line += "  (entered by %s)" % e["entered_by"]
            lines.append(line)
    n = len(listed)
    last_line = "%d %s" % (n, "discrepancy" if n == 1 else "discrepancies")
    if p["all"]:
        last_line += " (all statuses)"
    lines.append(last_line)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# ---------------------------------------------------------------- resolve

def _resolve(p, db, ledger_dir, now, deps):
    fl, det = deps["fl"], deps["det"]
    did = p["id"]
    rows = db.rows("discrepancy")
    row = next((r for r in rows if r["discrepancy_id"] == did), None)
    if row is None:
        return _fail("no discrepancy %s" % did, 1)
    if p["choice"] == "--value":
        claim = next((c for c in db.rows("claim") if c.get("claim_key") == row["claim_key"]), None)
        is_attr = claim is not None and claim.get("kind") == "attribute"
        if row["kind"] not in det.VALUE_KINDS or not is_attr:
            msg = ("--value has no effect on this %s discrepancy; use --accept to confirm it or --reopen "
                   "to reopen it" % row["kind"])
            if is_attr:
                other = next((r for r in rows if r["claim_key"] == row["claim_key"]
                              and r["kind"] in det.VALUE_KINDS), None)
                if other is not None:
                    msg += ", or set the value on %s (%s)" % (other["discrepancy_id"], other["kind"])
            return _fail(msg, 3)
    action = {"--value": "resolved", "--accept": "accepted", "--reopen": "reopened"}[p["choice"]]
    events = _get(fl.read(ledger_dir), "events")
    event = {"event_id": event_id(did, action, now), "at": now, "discrepancy_id": did, "action": action,
             "actor": p["actor"] if p["actor"] is not None else default_actor(), "note": p["note"],
             "value": p["value"], "fingerprint": _fingerprint(events, did, row)}
    fl.append(ledger_dir, [], [], [event])
    sys.stdout.write("Recorded %s for %s. The next build applies it.\n" % (action, did))
    return 0


# ---------------------------------------------------------------- correct

def _record(r, action, at, actor, note):
    return {"correction_id": _get(r, "correction_id"), "at": at, "action": action, "actor": actor,
            "note": note, "verb": _get(r, "verb"), "target": _get(r, "target"), "value": _get(r, "value")}


def _sent(msg_row):
    v = msg_row.get("sent_at") if msg_row is not None else None
    if v is None:
        return "-"
    if isinstance(v, datetime):
        if v.tzinfo is not None:
            v = v.astimezone(timezone.utc)
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def _statements(obs_rows, current, norm, val):
    groups = {}
    for i, o in enumerate(obs_rows):
        if o.get("kind") != "attribute" or o.get("run_id") not in current:
            continue
        key = (o.get("source_id"), o.get("message_id"), val(_stated(o)), norm(o.get("entity_name")),
               norm(o.get("attribute")))
        groups.setdefault(key, []).append((i, o))
    stmts = []
    for members in groups.values():
        types_by_run = {}
        for _, o in members:
            types_by_run.setdefault(o.get("run_id"), set()).add(norm(o.get("entity_type")))
        if any(len(t) > 1 for t in types_by_run.values()):
            sub = {}
            for m in members:
                sub.setdefault(norm(m[1].get("entity_type")), []).append(m)
            stmts.extend((s, True) for s in sub.values())
        else:
            stmts.append((members, False))
    stmts.sort(key=lambda s: s[0][0][0])
    return [([o for _, o in members], split) for members, split in stmts]


def _correct(p, db, workspace, ledger_dir, now, ask, deps):
    fl, cl, det = deps["fl"], deps["cl"], deps["det"]
    norm = fl.normalize

    def val(v):
        return det.canonical(norm(None if v is None else str(v)))

    actor = p["actor"] if p["actor"] is not None else default_actor()
    note = p["note"]
    form = p["form"]

    if form == "--withdraw":
        cid = p["withdraw"]
        records = cl.read(ledger_dir)
        if cid not in {_get(r, "correction_id") for r in cl.in_force(records)}:
            return _fail("no correction %s in force" % cid, 1)
        last = [r for r in records if _get(r, "correction_id") == cid][-1]
        cl.append(ledger_dir, [_record(last, "withdrawn", now, actor, note)])
        sys.stdout.write("Withdrew %s. The next build uses the statement as stated.\n" % cid)
        return 0

    first = None
    if form == "--missing":
        name, attribute, value = p["missing"]
        source, mid, quote = p["source"], p["message"], p["quote"]
        conv_ids = {c.get("conversation_id") for c in db.rows("conversation") if c.get("source_id") == source}
        if not conv_ids:
            if any(r.get("source_id") == source for r in db.rows("factpull_provenance")):
                return _fail("%s is a table; correct a cell of it with factpull correct --cell TABLE KEY "
                             "COLUMN VALUE" % source, 1)
            return _fail("%s is not a source of the last build; --missing takes mail, chat, a transcript "
                         "or a document" % source, 1)
        msgs = [m for m in db.rows("message") if m.get("conversation_id") in conv_ids]
        if mid is not None:
            msgs = [m for m in msgs if m.get("message_id") == mid]
            if not msgs:
                return _fail("no message %s in %s" % (mid, source), 1)
        q = _squash(quote)
        if not any(q in _squash(m.get("text") or "") for m in msgs):
            return _fail('%s doesn\'t contain "%s"; quote its own words' % (source, quote), 1)
        target = {"kind": "missing", "source_id": source, "message_id": mid, "quote": quote,
                  "entity_type": p["type"], "entity_name": name, "attribute": attribute}
        verb = "missing"
        value = value.strip()
    elif form == "--cell":
        table, key, column, value = p["cell"]
        cell = next((r for r in db.rows("factpull_provenance") if r.get("entity") == table
                     and str(r.get("entity_key")) == key and r.get("field") == column), None)
        if cell is None:
            return _fail("no cell %s in row %s of %s" % (column, key, table), 1)
        if db.columns(table)[:1] == [table + "_key"]:
            return _fail("%s has no key column, so its rows have no lasting name; correct a table with a "
                         "key column" % table, 1)
        target = {"kind": "cell", "source_id": cell.get("source_id"), "table": table, "row_key": key,
                  "column": column, "stated_value": cell.get("quote")}
        verb = "source_wrong"
        value = value.strip()
    else:
        value = p["value"]
        obs_rows = db.rows("observation")
        current = _current_runs(workspace, db, ledger_dir, fl, det)
        stmts = _statements(obs_rows, current, norm, val)
        if form == "--id":
            oid = p["id"]
            row = next((o for o in obs_rows if o.get("observation_id") == oid), None)
            if row is None:
                return _fail("no observation %s" % oid, 1)
            stmt = next((s for s in stmts if any(o is row for o in s[0])), ([row], False))
        else:
            name, attribute = p["pos"][0], p["pos"][1]
            nn, na = norm(name), norm(attribute)
            matching = [s for s in stmts if norm(s[0][0].get("entity_name")) == nn
                        and norm(s[0][0].get("attribute")) == na]
            remaining = matching if value is None else [
                s for s in matching if val(_stated(s[0][0])) != val(value)]
            if not remaining:
                if matching:
                    return _fail('every statement of %s for "%s" already says %s'
                                 % (attribute, name, value.strip()), 1)
                msg = 'no statement of %s for "%s"' % (attribute, name)
                names = list(dict.fromkeys(o.get("entity_name") for o in obs_rows
                                           if o.get("entity_name") is not None))
                close = difflib.get_close_matches(name, names, n=5, cutoff=0.6)
                if close:
                    msg += "; closest: " + ", ".join(close)
                return _fail(msg, 1)
            if len(remaining) > 1:
                messages = {}
                for m in db.rows("message"):
                    messages.setdefault(m.get("message_id"), m)
                out = []
                for members, _ in remaining:
                    o = members[0]
                    mid = o.get("message_id")
                    msg_row = messages.get(mid) if mid is not None else None
                    sender = msg_row.get("sender") if msg_row is not None else None
                    out.append('%s  %s  %s  %s  "%s"  = %s' % (
                        o.get("observation_id"), o.get("source_id"), "-" if sender is None else sender,
                        _sent(msg_row), o.get("quote"), _stated(o)))
                out.append("Name one: factpull correct --id %s ..." % remaining[0][0][0].get("observation_id"))
                sys.stdout.write("\n".join(out) + "\n")
                return 1
            stmt = remaining[0]
        members, split = stmt
        first = members[0]
        target = {"kind": "statement", "source_id": first.get("source_id"), "message_id": first.get("message_id"),
                  "quote": first.get("quote"), "stated_value": _stated(first),
                  "entity_name": first.get("entity_name"), "attribute": first.get("attribute"),
                  "entity_type": first.get("entity_type") if split else None}
        verb = p["verb"]
        if verb is None:
            if ask is None and sys.stdin.isatty():
                def ask(question):
                    sys.stdout.write(question)
                    sys.stdout.flush()
                    return sys.stdin.readline().strip()
            answer = ask(QUESTION) if ask is not None else None
            verb = ANSWERS.get(answer)
            if verb is None:
                return _fail("say what is wrong: --source-wrong VALUE (the source is wrong), --misread VALUE "
                             "(Factpull misread it) or --not-a-fact (it isn't a fact at all)", 3)
            if not _verb_fits(verb, value):
                return _usage(USAGE_CORRECT)
        value = None if verb == "not_a_fact" else value.strip()

    def same_target(a, b):
        if a.get("kind") == "statement" and b.get("kind") == "statement":
            return (a.get("source_id") == b.get("source_id") and a.get("message_id") == b.get("message_id")
                    and val(a.get("stated_value")) == val(b.get("stated_value"))
                    and all(norm(a.get(k)) == norm(b.get(k)) for k in ("entity_name", "attribute", "entity_type")))
        return a == b

    cid = cl.correction_id(target, verb, value, actor)
    records = cl.read(ledger_dir)
    inforce = cl.in_force(records)
    if any(_get(r, "correction_id") == cid for r in inforce):
        sys.stdout.write("Already recorded: %s.\n" % cid)
        return 0
    out = [_record(r, "withdrawn", now, _get(r, "actor"), _get(r, "note")) for r in inforce
           if _get(r, "actor") == actor and same_target(_get(r, "target"), target)]
    out.append({"correction_id": cid, "at": now, "action": "corrected", "actor": actor, "note": note,
                "verb": verb, "target": target, "value": value})

    new_events, decided = [], []
    if first is not None:
        stated = target["stated_value"]
        events = _get(fl.read(ledger_dir), "events")
        last = _last_events(events)
        drows = {r["discrepancy_id"]: r for r in db.rows("discrepancy")}
        ck = first.get("claim_key")
        for kind in det.VALUE_KINDS:
            did = det.discrepancy_id(kind, ck)
            ev = last.get(did)
            if (ev is not None and _get(ev, "action") == "resolved" and val(_get(ev, "value")) == val(stated)
                    and (value is None or val(value) != val(stated))):
                new_events.append({"event_id": event_id(did, "reopened", now), "at": now, "discrepancy_id": did,
                                   "action": "reopened", "actor": actor, "note": "corrected: %s" % cid,
                                   "value": None, "fingerprint": _fingerprint(events, did, drows.get(did))})
                decided.append(_get(ev, "value"))

    cl.append(ledger_dir, out)
    if new_events:
        fl.append(ledger_dir, [], [], new_events)

    if target["kind"] == "cell":
        what = "%s %s %s (%s)" % (target["table"], target["row_key"], target["column"], target["stated_value"])
    else:
        what = '%s "%s"' % (target["source_id"], target["quote"])
    text = "Recorded %s %s: %s now reads %s. The next build applies it.\n" % (
        verb, cid, what, value if value is not None else "not a fact")
    for v in decided:
        text += "The decision that the value is %s no longer counts.\n" % v
    sys.stdout.write(text)
    return 0
