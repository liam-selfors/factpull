"""The `report`, `review` and `history` verbs of Factpull."""

import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import duckdb

DONE = ("done", "complete", "completed", "closed", "finished", "resolved", "cancelled", "canceled")
STATUS_BY_ACTION = {"opened": "open", "reopened": "open", "resolved": "resolved", "accepted": "accepted", "closed": "closed"}

_USAGE = {
    "report": "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n",
    "review": "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n",
    "history": "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n",
}
_VALUE_OPTS = {
    "report": ("--since", "--until", "--workspace"),
    "review": ("--below", "--workspace"),
    "history": ("--type", "--workspace"),
}
_REQUIRED_TABLES = ("claim", "observation", "extraction_run", "discrepancy")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_NEWLINE_WS_RE = re.compile(r"\s*\n\s*")
_MIN = datetime.min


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
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, mod_name + ".py")
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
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
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _parse(verb, args, now):
    value_opts = _VALUE_OPTS[verb]
    opts = {}
    positional = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in value_opts:
            if arg in opts or i + 1 >= len(args):
                return None
            opts[arg] = args[i + 1]
            i += 2
        elif arg == "--json":
            if arg in opts:
                return None
            opts[arg] = True
            i += 1
        elif arg.startswith("-"):
            return None
        else:
            positional.append(arg)
            i += 1
    parsed = {"json": "--json" in opts, "workspace": opts.get("--workspace")}
    if verb == "history":
        if len(positional) != 1:
            return None
        parsed["name"] = positional[0]
        parsed["type"] = opts.get("--type")
        return parsed
    if positional:
        return None
    if verb == "report":
        since = opts.get("--since")
        until = opts.get("--until")
        for value in (since, until):
            if value is not None and not _is_date(value):
                return None
        if since is None and until is None:
            if now is None:
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            until = now[:10]
            since = _shift(until, -6)
        elif until is None:
            until = _shift(since, 6)
        elif since is None:
            since = _shift(until, -6)
        if since > until:
            return None
        parsed["since"] = since
        parsed["until"] = until
        return parsed
    below = 0.7
    if "--below" in opts:
        try:
            below = float(opts["--below"])
        except ValueError:
            return None
        if not (0 < below <= 1):
            return None
    parsed["below"] = below
    return parsed


# ---------------------------------------------------------------- database

def _read_db(con, with_values):
    tables = {
        row[0]
        for row in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    }
    if not all(t in tables for t in _REQUIRED_TABLES):
        return None
    data = {}
    data["claims"] = con.execute(
        "SELECT claim_key, kind, entity_type, entity_name, subject, target_name, "
        "current_value, first_seen FROM main.claim WHERE support > 0 ORDER BY rowid"
    ).fetchall()
    extra = ", value, target_name" if with_values else ""
    data["observations"] = con.execute(
        "SELECT observation_id, run_id, claim_key, source_id, message_id, location, "
        "quote, confidence" + extra + " FROM main.observation"
    ).fetchall()
    data["runs"] = con.execute(
        "SELECT run_id, source_id, started_at, content_hash, model_name, prompt_version "
        "FROM main.extraction_run"
    ).fetchall()
    data["discrepancies"] = con.execute(
        "SELECT discrepancy_id, claim_key, status FROM main.discrepancy"
    ).fetchall()
    data["messages"] = []
    if "message" in tables:
        data["messages"] = con.execute(
            "SELECT message_id, conversation_id, sent_at FROM main.message"
        ).fetchall()
    data["conversations"] = []
    if "conversation" in tables:
        data["conversations"] = con.execute(
            "SELECT conversation_id, started_at FROM main.conversation"
        ).fetchall()
    return data


def _utc(value):
    if value is None:
        return None
    if getattr(value, "tzinfo", None) is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


# ---------------------------------------------------------------- model

class _Model:
    def __init__(self, data, events, normalize, with_values):
        self.normalize = normalize

        latest = {}
        for run_id, source_id, started_at, content_hash, model_name, prompt_version in data["runs"]:
            best = latest.get(source_id)
            if best is None or (started_at, run_id) > (best[0], best[1]):
                latest[source_id] = (started_at, run_id, content_hash, model_name, prompt_version)
        current_runs = {
            row[0] for row in data["runs"] if (row[3], row[4], row[5]) == latest[row[1]][2:]
        }

        messages = {row[0]: (row[1], row[2]) for row in data["messages"]}
        conversations = {row[0]: row[1] for row in data["conversations"]}

        self.obs_by_key = {}
        self.cur_obs_by_key = {}
        for row in data["observations"]:
            message_id = row[4]
            said = None
            message = messages.get(message_id)
            if message is not None:
                said = message[1]
                if said is None:
                    said = conversations.get(message[0])
            obs = {
                "observation_id": row[0],
                "source_id": row[3],
                "message_id": message_id,
                "location": row[5],
                "quote": row[6],
                "confidence": float(row[7]),
                "said": _utc(said),
                "current": row[1] in current_runs,
            }
            if with_values:
                obs["value"] = row[8]
                obs["target_name"] = row[9]
            self.obs_by_key.setdefault(row[2], []).append(obs)
            if obs["current"]:
                self.cur_obs_by_key.setdefault(row[2], []).append(obs)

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
                "ntype": normalize(row[2]),
                "nname": normalize(row[3]),
                "nsubject": normalize(row[4]),
            }
            claim["ent"] = (claim["ntype"], claim["nname"])
            saids = [o["said"] for o in self.cur_obs_by_key.get(row[0], []) if o["said"] is not None]
            if saids:
                claim["date"] = min(saids).strftime("%Y-%m-%d")
                claim["date_source"] = "said"
            else:
                claim["date"] = _utc(row[7]).strftime("%Y-%m-%d")
                claim["date_source"] = "first_read"
            self.claims.append(claim)
            self.by_entity.setdefault(claim["ent"], []).append(claim)

        last_action = {}
        for event in events:
            last_action[_get(event, "discrepancy_id")] = _get(event, "action")
        self.open_by_key = {}
        for discrepancy_id, claim_key, status in data["discrepancies"]:
            if discrepancy_id in last_action:
                status = STATUS_BY_ACTION[last_action[discrepancy_id]]
            if status == "open":
                self.open_by_key.setdefault(claim_key, []).append(discrepancy_id)

    def open_discrepancies(self, ent):
        keys = {c["claim_key"] for c in self.by_entity.get(ent, [])}
        ids = []
        for key in keys:
            ids.extend(self.open_by_key.get(key, []))
        return sorted(ids)

    def related(self, ent, kind, subject):
        return [
            c for c in self.by_entity.get(ent, [])
            if c["kind"] == kind and c["nsubject"] == subject
        ]

    def unique(self, names):
        seen = set()
        out = []
        for name in names:
            key = self.normalize(name)
            if key not in seen:
                seen.add(key)
                out.append(name)
        return out

    def first_value(self, ent, subject):
        found = self.related(ent, "attribute", subject)
        return found[0]["current_value"] if found else None


def _evidence_item(obs):
    return {
        "observation_id": obs["observation_id"],
        "source_id": obs["source_id"],
        "message_id": obs["message_id"],
        "location": obs["location"],
        "quote": obs["quote"],
        "confidence": obs["confidence"],
    }


def _where(item):
    if item["message_id"] is not None:
        return f"message {item['message_id']}"
    return f"{item['location']}"


def _said_order(obs):
    return (obs["said"] is None, obs["said"] or _MIN, obs["observation_id"])


def _dumps(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _write_lines(lines):
    sys.stdout.write("".join(line + "\n" for line in lines))


def _tail_lines(entry):
    lines = []
    if entry["evidence"]:
        first = entry["evidence"][0]
        lines.append(f"    \"{first['quote']}\" {first['source_id']} [{_where(first)}]")
    if entry["open_discrepancies"]:
        lines.append("    open discrepancies: " + ", ".join(entry["open_discrepancies"]))
    return lines


# ---------------------------------------------------------------- report

def _report(model, since, until, as_json):
    normalize = model.normalize
    retired = {
        normalize(c["target_name"]) for c in model.claims
        if c["kind"] == "relationship" and c["ntype"] == "decision" and c["nsubject"] == "supersedes"
    }

    decisions = []
    for c in model.claims:
        if c["kind"] != "entity" or c["ntype"] != "decision":
            continue
        if c["nname"] in retired or not (since <= c["date"] <= until):
            continue
        ent = c["ent"]
        evidence = sorted(model.cur_obs_by_key.get(c["claim_key"], []), key=_said_order)
        decisions.append({
            "claim_key": c["claim_key"],
            "name": c["entity_name"],
            "date": c["date"],
            "date_source": c["date_source"],
            "attributes": [
                {"name": a["subject"], "value": a["current_value"]}
                for a in model.by_entity.get(ent, []) if a["kind"] == "attribute"
            ],
            "decided_by": model.unique(
                r["target_name"] for r in model.related(ent, "relationship", "decided_by")
            ),
            "open_discrepancies": model.open_discrepancies(ent),
            "evidence": [_evidence_item(o) for o in evidence],
        })
    decisions.sort(key=lambda d: (d["date"], normalize(d["name"]), d["claim_key"]))

    items = []
    for c in model.claims:
        if c["kind"] != "entity" or c["ntype"] != "action_item" or c["date"] > until:
            continue
        ent = c["ent"]
        status = model.first_value(ent, "status")
        if normalize(status) in DONE:
            continue
        owners = model.unique(
            r["target_name"] for r in model.related(ent, "relationship", "owned_by")
        )
        owner = ", ".join(owners) if owners else model.first_value(ent, "owner")
        due = model.first_value(ent, "due_date")
        evidence = sorted(model.cur_obs_by_key.get(c["claim_key"], []), key=_said_order)
        items.append({
            "claim_key": c["claim_key"],
            "name": c["entity_name"],
            "date": c["date"],
            "date_source": c["date_source"],
            "owner": owner,
            "due": due,
            "status": status,
            "overdue": _is_date(due) and due < until,
            "new": since <= c["date"] <= until,
            "open_discrepancies": model.open_discrepancies(ent),
            "evidence": [_evidence_item(o) for o in evidence],
        })

    def item_order(item):
        if item["overdue"]:
            group, key = 0, item["due"]
        elif _is_date(item["due"]):
            group, key = 1, item["due"]
        else:
            group, key = 2, item["date"]
        return (group, key, normalize(item["name"]), item["claim_key"])

    items.sort(key=item_order)

    if as_json:
        sys.stdout.write(_dumps({
            "since": since, "until": until, "decisions": decisions, "action_items": items,
        }))
        return 0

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
        lines.extend(_tail_lines(d))
    lines.append("")
    overdue = sum(1 for i in items if i["overdue"])
    header = f"Open action items ({len(items)}"
    if overdue:
        header += f", {overdue} overdue"
    lines.append(header + ")")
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
        lines.extend(_tail_lines(i))
    _write_lines(lines)
    return 0


# ---------------------------------------------------------------- review

def _review(model, below, as_json):
    listed = []
    for c in model.claims:
        observations = model.cur_obs_by_key.get(c["claim_key"], [])
        if not observations:
            continue
        confidence = max(o["confidence"] for o in observations)
        if confidence >= below:
            continue
        evidence = sorted(observations, key=lambda o: (-o["confidence"], o["observation_id"]))
        listed.append({
            "claim_key": c["claim_key"],
            "kind": c["kind"],
            "entity_type": c["entity_type"],
            "entity_name": c["entity_name"],
            "subject": c["subject"],
            "target_name": c["target_name"],
            "current_value": c["current_value"],
            "confidence": confidence,
            "evidence": [_evidence_item(o) for o in evidence],
        })
    listed.sort(key=lambda item: (item["confidence"], item["claim_key"]))

    if as_json:
        sys.stdout.write(_dumps(listed))
        return 0

    lines = []
    for item in listed:
        line = (
            f"{item['claim_key']}  {format(item['confidence'], '.2f')}  {item['kind']}  "
            f"{item['entity_type']} \"{item['entity_name']}\""
        )
        if item["subject"] is not None:
            line += f" {item['subject']}"
        if item["target_name"] is not None:
            line += f" -> \"{item['target_name']}\""
        if item["kind"] == "attribute":
            line += f" = {item['current_value']}"
        lines.append(line)
        for e in item["evidence"]:
            lines.append(
                f"  evidence: {e['source_id']} [{_where(e)}] "
                f"{format(e['confidence'], '.2f')}: \"{e['quote']}\""
            )
    noun = "claim" if len(listed) == 1 else "claims"
    lines.append(f"{len(listed)} {noun} to review (best confidence below {format(below, 'g')})")
    _write_lines(lines)
    return 0


# ---------------------------------------------------------------- history

def _timeline(model, claim):
    entries = []
    index = {}
    for obs in sorted(model.obs_by_key.get(claim["claim_key"], []), key=_said_order):
        value = obs["value"] if claim["kind"] == "attribute" else obs["target_name"]
        key = (value, obs["source_id"], obs["message_id"], obs["location"])
        if key in index:
            index[key][0]["current"] = index[key][0]["current"] or obs["current"]
            continue
        said = obs["said"]
        entry = {
            "value": value,
            "source_id": obs["source_id"],
            "message_id": obs["message_id"],
            "location": obs["location"],
            "quote": obs["quote"],
            "said": None if said is None else said.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "current": obs["current"],
        }
        pair = (entry, said)
        index[key] = pair
        entries.append(pair)
    return entries


def _history(model, name, type_, as_json):
    normalize = model.normalize
    nname = normalize(name)
    ntype = None if type_ is None else normalize(type_)
    entities = [
        c for c in model.claims
        if c["kind"] == "entity" and c["nname"] == nname and (ntype is None or c["ntype"] == ntype)
    ]
    if not entities:
        return _fail(f"no entity named {name}", 1)

    results = []
    for e in entities:
        ent = e["ent"]
        claims = []
        for c in model.by_entity.get(ent, []):
            if c["kind"] not in ("attribute", "relationship"):
                continue
            claims.append((c, _timeline(model, c)))
        results.append((e, {
            "claim_key": e["claim_key"],
            "entity_type": e["entity_type"],
            "name": e["entity_name"],
            "date": e["date"],
            "date_source": e["date_source"],
            "replaced_by": model.unique(
                r["entity_name"] for r in model.claims
                if r["kind"] == "relationship" and r["nsubject"] == "supersedes"
                and r["ntype"] == e["ntype"] and normalize(r["target_name"]) == e["nname"]
            ),
            "open_discrepancies": model.open_discrepancies(ent),
            "claims": [
                {
                    "claim_key": c["claim_key"],
                    "kind": c["kind"],
                    "subject": c["subject"],
                    "target_name": c["target_name"],
                    "current_value": c["current_value"],
                    "timeline": [entry for entry, _ in timeline],
                }
                for c, timeline in claims
            ],
        }, claims))

    if as_json:
        sys.stdout.write(_dumps([item for _, item, _ in results]))
        return 0

    lines = []
    for n, (e, item, claims) in enumerate(results):
        if n:
            lines.append("")
        head = f"{e['entity_type']} \"{e['entity_name']}\"  {item['date']}"
        if item["date_source"] == "first_read":
            head += " (first read)"
        if item["replaced_by"]:
            head += "  replaced by " + ", ".join(item["replaced_by"])
        lines.append(head)
        if item["open_discrepancies"]:
            lines.append("  open discrepancies: " + ", ".join(item["open_discrepancies"]))
        for c, timeline in claims:
            if c["kind"] == "attribute":
                lines.append(f"  {c['subject']}: {c['current_value']}")
            else:
                lines.append(f"  {c['subject']} -> \"{c['target_name']}\"")
            for entry, said in timeline:
                when = "undated" if said is None else said.strftime("%Y-%m-%d %H:%M")
                value = "-" if entry["value"] is None else entry["value"]
                line = (
                    f"    {when}  {value}  {entry['source_id']} [{_where(entry)}] "
                    f"\"{entry['quote']}\""
                )
                if not entry["current"]:
                    line += "  (earlier version)"
                lines.append(line)
    _write_lines(lines)
    return 0


# ---------------------------------------------------------------- main

def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def main(argv, *, repo_root=".", now=None):
    verb = argv[0]
    parsed = _parse(verb, argv[1:], now)
    if parsed is None:
        sys.stderr.write(_USAGE[verb])
        return 3

    fp_config = _load("fp-config", repo_root)
    fact_ledger = _load("fact-ledger", repo_root)
    try:
        workspace = fp_config.find_workspace(parsed["workspace"] or os.getcwd())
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
            data = _read_db(con, verb == "history")
        finally:
            con.close()
        if data is None:
            return _fail(f"no claims in {path}; build with conversation or document sources first", 1)
        ledger = fact_ledger.read(os.path.join(workspace, ".factpull", "ledger"))
        events = _get(ledger, "events")
    except (duckdb.Error, fact_ledger.LedgerError) as exc:
        return _fail(_NEWLINE_WS_RE.sub(" ", str(exc)).strip(), 1)

    model = _Model(data, events, fact_ledger.normalize, verb == "history")
    if verb == "report":
        return _report(model, parsed["since"], parsed["until"], parsed["json"])
    if verb == "review":
        return _review(model, parsed["below"], parsed["json"])
    return _history(model, parsed["name"], parsed["type"], parsed["json"])
