"""The `report`, `review` and `history` verbs over a built DuckDB database."""

import datetime as _dt
import importlib.util
import json
import os
import re
import sys

import duckdb

DONE = ("done", "complete", "completed", "closed", "finished", "resolved", "cancelled", "canceled")
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}

_USAGE = {
    "report": "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n",
    "review": "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n",
    "history": "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n",
}

_OPTIONS = {
    "report": {"--since": True, "--until": True, "--json": False, "--workspace": True},
    "review": {"--below": True, "--json": False, "--workspace": True},
    "history": {"--type": True, "--json": False, "--workspace": True},
}

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_REQUIRED = {"claim", "observation", "extraction_run", "discrepancy"}
_TS = "CAST(CAST({} AS TIMESTAMPTZ) AS TIMESTAMP)"


# ---------------------------------------------------------------- loading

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
    path = os.path.join(directory, name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------- arguments

def _is_date(text):
    if not isinstance(text, str) or not _DATE_RE.fullmatch(text):
        return False
    try:
        _dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _parse(argv):
    spec = _OPTIONS[argv[0]]
    opts = {}
    positional = []
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg in spec:
            if arg in opts:
                return None
            if spec[arg]:
                if i + 1 >= len(argv):
                    return None
                opts[arg] = argv[i + 1]
                i += 2
            else:
                opts[arg] = True
                i += 1
        elif arg.startswith("-"):
            return None
        else:
            positional.append(arg)
            i += 1
    return opts, positional


def _check(verb, parsed, now):
    if parsed is None:
        return None
    opts, positional = parsed
    args = {"json": "--json" in opts, "workspace": opts.get("--workspace")}
    if verb == "history":
        if len(positional) != 1:
            return None
        args["name"] = positional[0]
        args["type"] = opts.get("--type")
        return args
    if positional:
        return None
    if verb == "review":
        below = opts.get("--below", "0.7")
        try:
            value = float(below)
        except ValueError:
            return None
        if not (0 < value <= 1):
            return None
        args["below"] = value
        return args
    since = opts.get("--since")
    until = opts.get("--until")
    for given in (since, until):
        if given is not None and not _is_date(given):
            return None
    six = _dt.timedelta(days=6)
    if since is None and until is None:
        if now is None:
            now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        until_d = _dt.date.fromisoformat(now[:10])
        since_d = until_d - six
    elif until is None:
        since_d = _dt.date.fromisoformat(since)
        until_d = since_d + six
    elif since is None:
        until_d = _dt.date.fromisoformat(until)
        since_d = until_d - six
    else:
        since_d = _dt.date.fromisoformat(since)
        until_d = _dt.date.fromisoformat(until)
    if since_d > until_d:
        return None
    args["since"] = since_d.isoformat()
    args["until"] = until_d.isoformat()
    return args


# ---------------------------------------------------------------- errors

def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _oneline(exc):
    return re.sub(r"\s*\n\s*", " ", str(exc)).strip()


# ---------------------------------------------------------------- reading

def _read(con, verb):
    con.execute("SET TimeZone = 'UTC'")
    tables = {
        row[0]
        for row in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_catalog = current_database()"
        ).fetchall()
    }
    if not _REQUIRED <= tables:
        return None
    data = {}
    data["runs"] = con.execute(
        "SELECT run_id, source_id, content_hash, model_name, prompt_version, started_at "
        "FROM main.extraction_run"
    ).fetchall()
    data["claims"] = con.execute(
        "SELECT claim_key, kind, entity_type, entity_name, subject, target_name, current_value, "
        + _TS.format("first_seen")
        + " FROM main.claim WHERE support > 0 ORDER BY rowid"
    ).fetchall()
    extra = ", value, target_name" if verb == "history" else ""
    data["observations"] = con.execute(
        "SELECT observation_id, run_id, claim_key, source_id, message_id, location, quote, confidence"
        + extra
        + " FROM main.observation"
    ).fetchall()
    data["discrepancies"] = con.execute(
        "SELECT discrepancy_id, claim_key, status FROM main.discrepancy"
    ).fetchall()
    data["messages"] = []
    if "message" in tables:
        data["messages"] = con.execute(
            "SELECT message_id, conversation_id, " + _TS.format("sent_at") + " FROM main.message"
        ).fetchall()
    data["conversations"] = []
    if "conversation" in tables:
        data["conversations"] = con.execute(
            "SELECT conversation_id, " + _TS.format("started_at") + " FROM main.conversation"
        ).fetchall()
    data["claim_values"] = []
    if "claim_value" in tables:
        data["claim_values"] = con.execute(
            "SELECT claim_key, value FROM main.claim_value ORDER BY first_seen, value"
        ).fetchall()
    return data


# ---------------------------------------------------------------- model

class _Model:
    def __init__(self, data, events, norm, verb):
        self.norm = norm

        latest = {}
        for row in data["runs"]:
            current = latest.get(row[1])
            if current is None or (row[5], row[0]) > (current[5], current[0]):
                latest[row[1]] = row
        current_runs = {row[0] for row in data["runs"] if tuple(row[2:5]) == tuple(latest[row[1]][2:5])}

        messages = {}
        for message_id, conversation_id, sent_at in data["messages"]:
            messages.setdefault(message_id, (conversation_id, sent_at))
        conversations = {}
        for conversation_id, started_at in data["conversations"]:
            conversations.setdefault(conversation_id, started_at)

        def said(message_id):
            message = messages.get(message_id)
            if message is None:
                return None
            if message[1] is not None:
                return message[1]
            return conversations.get(message[0])

        self.current_obs = {}
        self.all_obs = {}
        for row in data["observations"]:
            obs = {
                "observation_id": row[0],
                "source_id": row[3],
                "message_id": row[4],
                "location": row[5],
                "quote": row[6],
                "confidence": float(row[7]),
                "said": said(row[4]),
                "current": row[1] in current_runs,
            }
            if verb == "history":
                obs["value"] = row[8]
                obs["target_name"] = row[9]
                self.all_obs.setdefault(row[2], []).append(obs)
            if obs["current"]:
                self.current_obs.setdefault(row[2], []).append(obs)

        last_action = {}
        for event in events:
            last_action[_get(event, "discrepancy_id")] = _get(event, "action")
        self.open_by_key = {}
        for discrepancy_id, claim_key, status in data["discrepancies"]:
            if discrepancy_id in last_action:
                status = STATUS_BY_ACTION[last_action[discrepancy_id]]
            if status == "open":
                self.open_by_key.setdefault(claim_key, []).append(discrepancy_id)

        self.wordings = {}
        for claim_key, value in data["claim_values"]:
            self.wordings.setdefault(claim_key, []).append(value)

        self.claims = []
        self.by_entity = {}
        for row in data["claims"]:
            claim = {
                "claim_key": row[0],
                "kind": row[1],
                "entity_type": row[2],
                "entity_name": row[3],
                "subject": row[4],
                "target_name": row[5],
                "current_value": row[6],
                "first_seen": row[7],
                "nt": norm(row[2]),
                "nn": norm(row[3]),
                "ns": norm(row[4]),
                "ntarget": norm(row[5]),
            }
            claim["entity"] = (claim["nt"], claim["nn"])
            self.claims.append(claim)
            self.by_entity.setdefault(claim["entity"], []).append(claim)

    def date(self, claim):
        times = [o["said"] for o in self.current_obs.get(claim["claim_key"], []) if o["said"] is not None]
        if times:
            return min(times).strftime("%Y-%m-%d"), "said"
        return claim["first_seen"].strftime("%Y-%m-%d"), "first_read"

    def open_discrepancies(self, claim):
        keys = {c["claim_key"] for c in self.by_entity[claim["entity"]]}
        return sorted(d for key in keys for d in self.open_by_key.get(key, []))

    def related(self, claim, kind, subject):
        return [
            c for c in self.by_entity[claim["entity"]]
            if c["kind"] == kind and c["ns"] == subject
        ]

    def dedup(self, names):
        seen = set()
        out = []
        for name in names:
            key = self.norm(name)
            if key not in seen:
                seen.add(key)
                out.append(name)
        return out

    def other_wordings(self, claim):
        return [v for v in self.wordings.get(claim["claim_key"], []) if self.norm(v) != claim["nn"]]

    def evidence_by_said(self, claim):
        return sorted(
            self.current_obs.get(claim["claim_key"], []),
            key=lambda o: (o["said"] is None, o["said"] or _dt.datetime.min, o["observation_id"]),
        )


def _where(message_id, location):
    if message_id is not None:
        return f"message {message_id}"
    return location


def _evidence_json(obs):
    return {
        "observation_id": obs["observation_id"],
        "source_id": obs["source_id"],
        "message_id": obs["message_id"],
        "location": obs["location"],
        "quote": obs["quote"],
        "confidence": obs["confidence"],
    }


def _dump(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


# ---------------------------------------------------------------- report

def _report(model, args):
    since, until = args["since"], args["until"]

    retired = {
        c["ntarget"] for c in model.claims
        if c["kind"] == "relationship" and c["nt"] == "decision" and c["ns"] == "supersedes"
    }

    decisions = []
    for claim in model.claims:
        if claim["kind"] != "entity" or claim["nt"] != "decision" or claim["nn"] in retired:
            continue
        date, source = model.date(claim)
        if not (since <= date <= until):
            continue
        decisions.append({
            "claim_key": claim["claim_key"],
            "name": claim["entity_name"],
            "date": date,
            "date_source": source,
            "attributes": [
                {"name": c["subject"], "value": c["current_value"]}
                for c in model.by_entity[claim["entity"]] if c["kind"] == "attribute"
            ],
            "decided_by": model.dedup(
                [c["target_name"] for c in model.related(claim, "relationship", "decided_by")]
            ),
            "open_discrepancies": model.open_discrepancies(claim),
            "evidence": model.evidence_by_said(claim),
            "also_worded_as": model.other_wordings(claim),
            "_order": (date, claim["nn"], claim["claim_key"]),
        })
    decisions.sort(key=lambda d: d["_order"])

    items = []
    for claim in model.claims:
        if claim["kind"] != "entity" or claim["nt"] != "action_item":
            continue
        date, source = model.date(claim)
        if date > until:
            continue
        statuses = model.related(claim, "attribute", "status")
        status = statuses[0]["current_value"] if statuses else None
        if model.norm(status) in DONE:
            continue
        owners = model.dedup(
            [c["target_name"] for c in model.related(claim, "relationship", "owned_by")]
        )
        owner_attrs = model.related(claim, "attribute", "owner")
        if owners:
            owner = ", ".join(owners)
        elif owner_attrs:
            owner = owner_attrs[0]["current_value"]
        else:
            owner = None
        dues = model.related(claim, "attribute", "due_date")
        due = dues[0]["current_value"] if dues else None
        dated = _is_date(due)
        overdue = dated and due < until
        if overdue:
            order = (0, due)
        elif dated:
            order = (1, due)
        else:
            order = (2, date)
        items.append({
            "claim_key": claim["claim_key"],
            "name": claim["entity_name"],
            "date": date,
            "date_source": source,
            "owner": owner,
            "due": due,
            "status": status,
            "overdue": overdue,
            "new": since <= date <= until,
            "open_discrepancies": model.open_discrepancies(claim),
            "evidence": model.evidence_by_said(claim),
            "also_worded_as": model.other_wordings(claim),
            "_order": order + (claim["nn"], claim["claim_key"]),
        })
    items.sort(key=lambda i: i["_order"])

    if args["json"]:
        def clean(entry):
            out = {k: v for k, v in entry.items() if k != "_order"}
            out["evidence"] = [_evidence_json(o) for o in entry["evidence"]]
            return out
        _dump({
            "since": since,
            "until": until,
            "decisions": [clean(d) for d in decisions],
            "action_items": [clean(i) for i in items],
        })
        return 0

    def tail(lines, entry):
        if entry["evidence"]:
            first = entry["evidence"][0]
            lines.append(
                f'    "{first["quote"]}" {first["source_id"]} '
                f'[{_where(first["message_id"], first["location"])}]'
            )
        if entry["also_worded_as"]:
            lines.append("    also worded as: " + ", ".join(f'"{w}"' for w in entry["also_worded_as"]))
        if entry["open_discrepancies"]:
            lines.append("    open discrepancies: " + ", ".join(entry["open_discrepancies"]))

    overdue_count = sum(1 for i in items if i["overdue"])
    lines = [f"Decisions and open action items, {since} to {until}", "", f"Decisions ({len(decisions)})"]
    if not decisions:
        lines.append("- none")
    for d in decisions:
        head = f"- {d['date']}"
        if d["date_source"] == "first_read":
            head += " (first read)"
        head += f"  {d['name']}"
        if d["attributes"]:
            head += " (" + "; ".join(f"{a['name']}: {a['value']}" for a in d["attributes"]) + ")"
        if d["decided_by"]:
            head += ", decided by " + ", ".join(d["decided_by"])
        lines.append(head)
        tail(lines, d)
    lines.append("")
    heading = f"Open action items ({len(items)}"
    if overdue_count:
        heading += f", {overdue_count} overdue"
    lines.append(heading + ")")
    if not items:
        lines.append("- none")
    for i in items:
        owner = "-" if i["owner"] is None else i["owner"]
        due = "-" if i["due"] is None else i["due"]
        head = f"- {i['name']}  owner: {owner}  due: {due}"
        if i["status"] is not None:
            head += f"  status: {i['status']}"
        if i["overdue"]:
            head += "  OVERDUE"
        if i["new"]:
            head += "  NEW"
        lines.append(head)
        tail(lines, i)
    sys.stdout.write("".join(line + "\n" for line in lines))
    return 0


# ---------------------------------------------------------------- review

def _review(model, args):
    below = args["below"]
    listed = []
    for claim in model.claims:
        obs = model.current_obs.get(claim["claim_key"])
        if not obs:
            continue
        confidence = max(o["confidence"] for o in obs)
        if confidence < below:
            evidence = sorted(obs, key=lambda o: (-o["confidence"], o["observation_id"]))
            listed.append((confidence, claim, evidence))
    listed.sort(key=lambda t: (t[0], t[1]["claim_key"]))

    if args["json"]:
        _dump([
            {
                "claim_key": c["claim_key"],
                "kind": c["kind"],
                "entity_type": c["entity_type"],
                "entity_name": c["entity_name"],
                "subject": c["subject"],
                "target_name": c["target_name"],
                "current_value": c["current_value"],
                "confidence": conf,
                "evidence": [_evidence_json(o) for o in ev],
            }
            for conf, c, ev in listed
        ])
        return 0

    lines = []
    for conf, c, ev in listed:
        line = f'{c["claim_key"]}  {format(conf, ".2f")}  {c["kind"]}  {c["entity_type"]} "{c["entity_name"]}"'
        if c["subject"] is not None:
            line += f" {c['subject']}"
        if c["target_name"] is not None:
            line += f' -> "{c["target_name"]}"'
        if c["kind"] == "attribute":
            line += f" = {c['current_value']}"
        lines.append(line)
        for o in ev:
            lines.append(
                f'  evidence: {o["source_id"]} [{_where(o["message_id"], o["location"])}] '
                f'{format(o["confidence"], ".2f")}: "{o["quote"]}"'
            )
    noun = "claim" if len(listed) == 1 else "claims"
    lines.append(f"{len(listed)} {noun} to review (best confidence below {format(below, 'g')})")
    sys.stdout.write("".join(line + "\n" for line in lines))
    return 0


# ---------------------------------------------------------------- history

def _timeline(model, claim):
    observations = sorted(
        model.all_obs.get(claim["claim_key"], []),
        key=lambda o: (o["said"] is None, o["said"] or _dt.datetime.min, o["observation_id"]),
    )
    entries = []
    seen = {}
    for o in observations:
        value = o["value"] if claim["kind"] == "attribute" else o["target_name"]
        key = (value, o["source_id"], o["message_id"], o["location"])
        if key in seen:
            seen[key]["current"] = seen[key]["current"] or o["current"]
            continue
        entry = {
            "value": value,
            "source_id": o["source_id"],
            "message_id": o["message_id"],
            "location": o["location"],
            "quote": o["quote"],
            "said": None if o["said"] is None else o["said"].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "current": o["current"],
        }
        seen[key] = entry
        entries.append(entry)
    return entries


def _history(model, args):
    name = model.norm(args["name"])
    wanted_type = None if args["type"] is None else model.norm(args["type"])
    entities = [
        c for c in model.claims
        if c["kind"] == "entity" and c["nn"] == name and (wanted_type is None or c["nt"] == wanted_type)
    ]
    if not entities:
        return _fail(f"no entity named {args['name']}", 1)

    items = []
    for entity in entities:
        date, source = model.date(entity)
        items.append({
            "claim_key": entity["claim_key"],
            "entity_type": entity["entity_type"],
            "name": entity["entity_name"],
            "date": date,
            "date_source": source,
            "replaced_by": model.dedup([
                c["entity_name"] for c in model.claims
                if c["kind"] == "relationship" and c["ns"] == "supersedes"
                and c["nt"] == entity["nt"] and c["ntarget"] == entity["nn"]
            ]),
            "open_discrepancies": model.open_discrepancies(entity),
            "claims": [
                {
                    "claim_key": c["claim_key"],
                    "kind": c["kind"],
                    "subject": c["subject"],
                    "target_name": c["target_name"],
                    "current_value": c["current_value"],
                    "timeline": _timeline(model, c),
                }
                for c in model.by_entity[entity["entity"]]
                if c["kind"] in ("attribute", "relationship")
            ],
        })

    if args["json"]:
        _dump(items)
        return 0

    blocks = []
    for item in items:
        head = f'{item["entity_type"]} "{item["name"]}"  {item["date"]}'
        if item["date_source"] == "first_read":
            head += " (first read)"
        if item["replaced_by"]:
            head += "  replaced by " + ", ".join(item["replaced_by"])
        lines = [head]
        if item["open_discrepancies"]:
            lines.append("  open discrepancies: " + ", ".join(item["open_discrepancies"]))
        for c in item["claims"]:
            if c["kind"] == "attribute":
                lines.append(f"  {c['subject']}: {c['current_value']}")
            else:
                lines.append(f'  {c["subject"]} -> "{c["target_name"]}"')
            for e in c["timeline"]:
                said = "undated" if e["said"] is None else e["said"][:10] + " " + e["said"][11:16]
                value = "-" if e["value"] is None else e["value"]
                line = (
                    f'    {said}  {value}  {e["source_id"]} '
                    f'[{_where(e["message_id"], e["location"])}] "{e["quote"]}"'
                )
                if not e["current"]:
                    line += "  (earlier version)"
                lines.append(line)
        blocks.append("".join(line + "\n" for line in lines))
    sys.stdout.write("\n".join(blocks))
    return 0


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    args = _check(verb, _parse(argv), now)
    if args is None:
        sys.stderr.write(_USAGE[verb])
        return 3

    fp_config = _load("fp-config", repo_root)
    fact_ledger = _load("fact-ledger", repo_root)

    try:
        workspace = fp_config.find_workspace(
            args["workspace"] if args["workspace"] is not None else os.getcwd()
        )
        config = fp_config.load_config(workspace)
    except fp_config.ConfigError as exc:
        return _fail(str(exc), 3)

    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        return _fail(f"{verb} supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        return _fail(f"no database at {path}; run factpull build first", 1)

    try:
        con = duckdb.connect(path, read_only=True)
        try:
            data = _read(con, verb)
        finally:
            con.close()
        if data is None:
            return _fail(f"no claims in {path}; build with conversation or document sources first", 1)
        ledger = fact_ledger.read(os.path.join(workspace, ".factpull", "ledger"))
        events = _get(ledger, "events")
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        return _fail(_oneline(exc), 1)

    model = _Model(data, events, fact_ledger.normalize, verb)
    if verb == "report":
        return _report(model, args)
    if verb == "review":
        return _review(model, args)
    return _history(model, args)
