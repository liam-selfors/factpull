"""Discrepancy task: the `discrepancies`, `resolve` and `correct` verbs."""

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

STATUS_BY_ACTION = {
    "opened": "open",
    "reopened": "open",
    "resolved": "resolved",
    "accepted": "accepted",
    "closed": "closed",
}

_KIND_ORDER = {
    kind: index
    for index, kind in enumerate(
        ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")
    )
}

_USAGE = {
    "discrepancies": "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n",
    "resolve": "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] "
    "[--actor ACTOR] [--workspace DIR]\n",
    "correct": "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw CORRECTION_ID "
    "--note NOTE\n",
}

_OPTIONS = {
    "discrepancies": {"--json": 0, "--all": 0, "--kind": 1, "--workspace": 1},
    "resolve": {"--value": 1, "--accept": 0, "--reopen": 0, "--note": 1, "--actor": 1, "--workspace": 1},
    "correct": {
        "--note": 1,
        "--actor": 1,
        "--workspace": 1,
        "--id": 1,
        "--cell": 3,
        "--missing": 3,
        "--type": 1,
        "--source": 1,
        "--quote": 1,
        "--message": 1,
        "--withdraw": 1,
        "--source-wrong": 0,
        "--misread": 0,
        "--not-a-fact": 0,
    },
}

_VERB_FLAGS = (("--source-wrong", "source_wrong"), ("--misread", "misread"), ("--not-a-fact", "not_a_fact"))

_QUESTION = (
    "What is wrong with it?\n  1. The source is wrong\n  2. Factpull misread the source\n"
    "  3. It isn't a fact at all\nChoose 1, 2 or 3: "
)

_CHOICES = {"1": "source_wrong", "2": "misread", "3": "not_a_fact"}

_SAY = (
    "say what is wrong: --source-wrong VALUE (the source is wrong), --misread VALUE "
    "(Factpull misread it) or --not-a-fact (it isn't a fact at all)"
)

_RECORD_KEYS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")


class _Fail(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent
    return os.path.dirname(here)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    loaded = sys.modules.get(name)
    if loaded is not None and os.path.realpath(getattr(loaded, "__file__", None) or "") == os.path.realpath(path):
        return loaded
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


def default_actor() -> str:
    try:
        return "person:" + getpass.getuser()
    except Exception:
        return "person:unknown"


def event_id(discrepancy_id: str, action: str, at: str) -> str:
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _parse(args, options):
    opts, pos, i = {}, [], 0
    while i < len(args):
        arg = args[i]
        n = options.get(arg)
        if n is None:
            if arg.startswith("--"):
                return None
            pos.append(arg)
            i += 1
            continue
        if arg in opts or i + n >= len(args):
            return None
        opts[arg] = args[i + 1:i + 1 + n] if n > 1 else (args[i + 1] if n else True)
        i += 1 + n
    return opts, pos


def _check_discrepancies(opts, pos):
    if pos:
        return None
    return {
        "workspace": opts.get("--workspace"),
        "json": "--json" in opts,
        "all": "--all" in opts,
        "kind": opts.get("--kind"),
    }


def _check_resolve(opts, pos):
    actions = [a for f, a in (("--value", "resolved"), ("--accept", "accepted"), ("--reopen", "reopened")) if f in opts]
    if len(pos) != 1 or len(actions) != 1:
        return None
    return {
        "workspace": opts.get("--workspace"),
        "id": pos[0],
        "action": actions[0],
        "value": opts.get("--value"),
        "note": opts.get("--note"),
        "actor": opts.get("--actor"),
    }


def _check_correct(opts, pos):
    forms = [f for f in ("--id", "--cell", "--missing", "--withdraw") if f in opts]
    verbs = [v for f, v in _VERB_FLAGS if f in opts]
    extras = [f for f in ("--type", "--source", "--quote", "--message") if f in opts]
    if "--note" not in opts or len(forms) > 1 or len(verbs) > 1:
        return None
    form = forms[0] if forms else "name"
    verb = verbs[0] if verbs else None
    base = {
        "form": form,
        "note": opts["--note"],
        "actor": opts.get("--actor"),
        "workspace": opts.get("--workspace"),
    }
    if form == "--missing":
        if pos or verbs or not all(f in opts for f in ("--type", "--source", "--quote")):
            return None
        return dict(
            base,
            verb="missing",
            missing=opts["--missing"],
            type=opts["--type"],
            source=opts["--source"],
            quote=opts["--quote"],
            message=opts.get("--message"),
        )
    if form == "--withdraw":
        if pos or verbs or extras:
            return None
        return dict(base, withdraw=opts["--withdraw"])
    fixed = 2 if form == "name" else 0
    rest = pos[fixed:]
    if extras or len(pos) < fixed or len(rest) > 1:
        return None
    value = rest[0] if rest else None
    if form == "--cell":
        if verb not in (None, "source_wrong"):
            return None
        verb = "source_wrong"
    if verb in ("source_wrong", "misread") and value is None:
        return None
    if verb == "not_a_fact" and value is not None:
        return None
    return dict(
        base,
        verb=verb,
        value=value,
        name=pos[0] if fixed else None,
        attribute=pos[1] if fixed else None,
        id=opts.get("--id"),
        cell=opts.get("--cell"),
    )


def _fail(message, code):
    sys.stderr.write(f"factpull: {message}\n")
    return code


def _rows(con, sql, params=()):
    cur = con.execute(sql, list(params))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _has_table(con, name):
    count = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
        [name],
    ).fetchone()[0]
    return count > 0


def _open(config, check_discrepancy):
    output = _get(config, "output")
    if _get(output, "target") != "duckdb":
        raise _Fail("discrepancies supports only the duckdb target", 3)
    path = _get(output, "duckdb_path")
    if not os.path.isfile(path):
        raise _Fail(f"no database at {path}; run factpull build first", 1)
    con = duckdb.connect(path, read_only=True)
    if check_discrepancy and not _has_table(con, "discrepancy"):
        con.close()
        raise _Fail(f"no discrepancies in {path}; build with conversation or document sources first", 1)
    return con


def _discrepancies(form, config, ledger_dir, led, repo_root, now, ask):
    con = _open(config, True)
    try:
        rows = _rows(con, "SELECT * FROM main.discrepancy")
        claims = {c["claim_key"]: c for c in _rows(con, "SELECT * FROM main.claim")}
        evidence = {}
        for item in _rows(
            con,
            "SELECT x.discrepancy_id, o.observation_id, o.source_id, o.message_id, o.location, o.quote, "
            "o.confidence FROM main.discrepancy_observation x "
            "JOIN main.observation o ON o.observation_id = x.observation_id ORDER BY o.observation_id",
        ):
            evidence.setdefault(item.pop("discrepancy_id"), []).append(item)
    finally:
        con.close()
    last = {}
    for event in _get(led.read(ledger_dir), "events"):
        last[_get(event, "discrepancy_id")] = STATUS_BY_ACTION[_get(event, "action")]
    listed = []
    for row in rows:
        status = last.get(row["discrepancy_id"], row["status"])
        if (form["all"] or status == "open") and (form["kind"] is None or row["kind"] == form["kind"]):
            listed.append((row, status))
    listed.sort(key=lambda p: (_KIND_ORDER.get(p[0]["kind"], len(_KIND_ORDER)), p[0]["discrepancy_id"]))

    if form["json"]:
        items = []
        for row, status in listed:
            claim = claims[row["claim_key"]]
            items.append(
                {
                    "discrepancy_id": row["discrepancy_id"],
                    "kind": row["kind"],
                    "status": status,
                    "claim_key": row["claim_key"],
                    "entity_type": claim["entity_type"],
                    "entity_name": claim["entity_name"],
                    "subject": claim["subject"],
                    "target_name": claim["target_name"],
                    "current_value": claim["current_value"],
                    "values": row["observed_values"].split(" / "),
                    "source_ids": row["source_ids"].split(", "),
                    "suggested_check": row["suggested_check"],
                    "opened_at": None if row["opened_at"] is None else row["opened_at"].isoformat(),
                    "support": int(claim["support"]),
                    "runs": int(claim["runs"]),
                    "evidence": [
                        dict(item, confidence=float(item["confidence"]))
                        for item in evidence.get(row["discrepancy_id"], [])
                    ],
                }
            )
        sys.stdout.write(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return 0

    lines = []
    for row, status in listed:
        claim = claims[row["claim_key"]]
        first = f'{row["discrepancy_id"]}  {row["kind"]}  {status}  {claim["entity_type"]} "{claim["entity_name"]}"'
        if claim["subject"] is not None:
            first += f' {claim["subject"]}'
        lines.append(first)
        lines.append(f'  values: {row["observed_values"]}')
        lines.append(f'  check: {row["suggested_check"]}')
        for item in evidence.get(row["discrepancy_id"], []):
            where = item["location"] if item["message_id"] is None else f'message {item["message_id"]}'
            lines.append(f'  evidence: {item["source_id"]} [{where}]: "{item["quote"]}"')
    count = len(listed)
    total = f"{count} discrepanc{'y' if count == 1 else 'ies'}"
    if form["all"]:
        total += " (all statuses)"
    lines.append(total)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _resolve(form, config, ledger_dir, led, repo_root, now, ask):
    con = _open(config, True)
    try:
        rows = _rows(con, "SELECT discrepancy_id, kind, claim_key, observed_values FROM main.discrepancy")
        found = [r for r in rows if r["discrepancy_id"] == form["id"]]
        if not found:
            raise _Fail(f"no discrepancy {form['id']}", 1)
        row = found[0]
        if form["action"] == "resolved":
            kinds = _load("discrepancy-detector", repo_root).VALUE_KINDS
            attribute = _rows(con, "SELECT kind FROM main.claim WHERE claim_key = ?", [row["claim_key"]])[:1] == [
                {"kind": "attribute"}
            ]
            if row["kind"] not in kinds or not attribute:
                message = (
                    f"--value has no effect on this {row['kind']} discrepancy; "
                    "use --accept to confirm it or --reopen to reopen it"
                )
                others = [r for r in rows if attribute and r["claim_key"] == row["claim_key"] and r["kind"] in kinds]
                if others:
                    message += f", or set the value on {others[0]['discrepancy_id']} ({others[0]['kind']})"
                raise _Fail(message, 3)
    finally:
        con.close()
    events = _get(led.read(ledger_dir), "events")
    prints = [
        _get(e, "fingerprint")
        for e in events
        if _get(e, "discrepancy_id") == form["id"] and _get(e, "fingerprint") is not None
    ]
    fingerprint = prints[-1] if prints else "|".join(row["observed_values"].split(" / "))
    actor = default_actor() if form["actor"] is None else form["actor"]
    event = {
        "event_id": event_id(form["id"], form["action"], now),
        "at": now,
        "discrepancy_id": form["id"],
        "action": form["action"],
        "actor": actor,
        "note": form["note"],
        "value": form["value"],
        "fingerprint": fingerprint,
    }
    led.append(ledger_dir, [], [], [event])
    sys.stdout.write(f"Recorded {form['action']} for {form['id']}. The next build applies it.\n")
    return 0


def _tty_ask(question):
    sys.stdout.write(question)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


def _ask_verb(ask):
    if ask is None and sys.stdin.isatty():
        ask = _tty_ask
    verb = _CHOICES.get(ask(_QUESTION)) if ask is not None else None
    if verb is None:
        raise _Fail(_SAY, 3)
    return verb


def _dash(value):
    return "-" if value is None else value


def _text(value):
    return None if value is None else str(value)


def _message_lookup(con):
    if not _has_table(con, "message"):
        return {}
    found = {}
    for mid, sender, sent in con.execute(
        "SELECT CAST(message_id AS VARCHAR), CAST(sender AS VARCHAR), CAST(sent_at AS VARCHAR) "
        "FROM main.message WHERE message_id IS NOT NULL"
    ).fetchall():
        found.setdefault(mid, (_dash(sender), _dash(sent)))
    return found


def _statement(obs, stated):
    return {
        "kind": "statement",
        "source_id": obs["source_id"],
        "claim_id": obs["claim_id"],
        "message_id": obs["message_id"],
        "stated_value": stated,
        "quote": obs["quote"],
    }


def _statement_target(con, form, led, canon):
    if form["form"] == "--id":
        found = _rows(
            con,
            "SELECT observation_id, source_id, claim_id, message_id, value, quote "
            "FROM main.observation WHERE observation_id = ?",
            [form["id"]],
        )
        if not found:
            raise _Fail(f"no observation {form['id']}", 1)
        return _statement(found[0], canon(found[0]["value"]))
    name, attribute, value = form["name"], form["attribute"], form["value"]
    runs = sorted(
        _rows(con, "SELECT run_id, source_id, pass_no, started_at FROM main.extraction_run"),
        key=lambda r: r["started_at"],
    )
    current = set({(r["source_id"], r["pass_no"]): r["run_id"] for r in runs}.values())
    key_name, key_attribute = led.normalize(name), led.normalize(attribute)
    groups = {}
    for obs in _rows(
        con,
        "SELECT observation_id, run_id, source_id, claim_id, message_id, entity_name, attribute, value, quote "
        "FROM main.observation WHERE kind = 'attribute'",
    ):
        if (
            obs["run_id"] in current
            and led.normalize(obs["entity_name"]) == key_name
            and led.normalize(obs["attribute"]) == key_attribute
        ):
            stated = canon(obs["value"])
            groups.setdefault(
                (obs["source_id"], obs["claim_id"], obs["message_id"], stated, obs["quote"]), (obs, stated)
            )
    found = list(groups.values())
    wanted = None if value is None else canon(value)
    left = [(obs, stated) for obs, stated in found if stated != wanted]
    if not left:
        if found:
            raise _Fail(f'every statement of {attribute} for "{name}" already says {value}', 1)
        names = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT entity_name FROM main.observation WHERE entity_name IS NOT NULL"
            ).fetchall()
        ]
        close = difflib.get_close_matches(name, names, n=5, cutoff=0.6)
        hint = f"; closest: {', '.join(close)}" if close else ""
        raise _Fail(f'no statement of {attribute} for "{name}"{hint}', 1)
    if len(left) > 1:
        messages = _message_lookup(con)
        lines = []
        for obs, stated in left:
            sender, sent = messages.get(_text(obs["message_id"]), ("-", "-"))
            lines.append(f'{obs["observation_id"]}  {obs["source_id"]}  {sender}  {sent}  "{obs["quote"]}"  = {stated}')
        lines.append(f"Name one: factpull correct --id {left[0][0]['observation_id']} ...")
        sys.stdout.write("\n".join(lines) + "\n")
        return None
    return _statement(*left[0])


def _cell_target(con, form, canon):
    table, key, column = form["cell"]
    cells = _rows(
        con,
        "SELECT source_id, location, quote FROM main.factpull_provenance "
        "WHERE entity = ? AND entity_key = ? AND field = ?",
        [table, key, column],
    )
    if not cells:
        raise _Fail(f"no cell {column} in row {key} of {table}", 1)
    first = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'main' AND table_name = ? "
        "ORDER BY ordinal_position LIMIT 1",
        [table],
    ).fetchall()
    if first == [(table + "_key",)]:
        raise _Fail(f"{table} has no key column, so its rows have no lasting name; correct a table with a key column", 1)
    cell = cells[0]
    target = {
        "kind": "cell",
        "source_id": cell["source_id"],
        "table": table,
        "row_key": key,
        "column": column,
        "stated_value": canon(cell["quote"]),
    }
    return target, cell["location"]


def _record(record):
    return {key: _get(record, key) for key in _RECORD_KEYS}


def _withdraw(form, ledger_dir, cor, actor, now):
    cid = form["withdraw"]
    last = [r for r in cor.in_force(cor.read(ledger_dir)) if _get(r, "correction_id") == cid]
    if not last:
        raise _Fail(f"no correction {cid} in force", 1)
    cor.append(
        ledger_dir,
        [dict(_record(last[0]), action="withdrawn", at=now, actor=actor, note=form["note"])],
    )
    sys.stdout.write(f"Withdrew {cid}. The next build uses the statement as stated.\n")
    return 0


def _correct_in(form, config, ledger_dir, led, cor, repo_root, now, ask):
    actor = default_actor() if form["actor"] is None else form["actor"]
    if form["form"] == "--withdraw":
        return _withdraw(form, ledger_dir, cor, actor, now)
    det = _load("discrepancy-detector", repo_root)

    def canon(text):
        return det.canonical(led.normalize(text))

    if form["form"] == "--missing":
        name, attribute, value = form["missing"]
        target = {
            "kind": "missing",
            "source_id": form["source"],
            "message_id": form["message"],
            "quote": form["quote"],
            "entity_type": form["type"],
            "entity_name": name,
            "attribute": attribute,
        }
        shown = form["quote"]
        verb = "missing"
    else:
        value = form["value"]
        con = _open(config, False)
        try:
            if form["form"] == "--cell":
                target, shown = _cell_target(con, form, canon)
            else:
                target = _statement_target(con, form, led, canon)
                if target is None:
                    return 1
                shown = target["quote"]
        finally:
            con.close()
        verb = form["verb"] or _ask_verb(ask)
    stored = None if verb == "not_a_fact" else canon(value)
    cid = cor.correction_id(target, verb, stored, actor)
    force = cor.in_force(cor.read(ledger_dir))
    if any(_get(r, "correction_id") == cid for r in force):
        sys.stdout.write(f"Already recorded: {cid}.\n")
        return 0
    records = [
        dict(_record(r), at=now, action="withdrawn")
        for r in force
        if _get(r, "actor") == actor and _get(r, "target") == target
    ]
    records.append(
        {
            "correction_id": cid,
            "at": now,
            "action": "corrected",
            "actor": actor,
            "note": form["note"],
            "verb": verb,
            "target": target,
            "value": stored,
        }
    )
    cor.append(ledger_dir, records)
    reads = "not a fact" if stored is None else stored
    sys.stdout.write(
        f'Recorded {verb} {cid}: {target["source_id"]} "{shown}" now reads {reads}. The next build applies it.\n'
    )
    return 0


def _correct(form, config, ledger_dir, led, repo_root, now, ask):
    cor = _load("correction-ledger", repo_root)
    try:
        return _correct_in(form, config, ledger_dir, led, cor, repo_root, now, ask)
    except cor.CorrectionError as exc:
        raise _Fail(str(exc), 1)


_CHECKS = {"discrepancies": _check_discrepancies, "resolve": _check_resolve, "correct": _check_correct}
_RUNNERS = {"discrepancies": _discrepancies, "resolve": _resolve, "correct": _correct}


def main(argv, *, repo_root=".", now=None, ask=None) -> int:
    verb = argv[0]
    parsed = _parse(argv[1:], _OPTIONS[verb])
    form = None if parsed is None else _CHECKS[verb](*parsed)
    if form is None:
        sys.stderr.write(_USAGE[verb])
        return 3
    fp_config = _load("fp-config", repo_root)
    led = _load("fact-ledger", repo_root)
    at = now if now is not None else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        workspace = fp_config.find_workspace(form["workspace"] or os.getcwd())
        config = fp_config.load_config(workspace)
        ledger_dir = os.path.join(workspace, ".factpull", "ledger")
        return _RUNNERS[verb](form, config, ledger_dir, led, repo_root, at, ask)
    except fp_config.ConfigError as exc:
        return _fail(str(exc), 3)
    except _Fail as exc:
        return _fail(exc.message, exc.code)
    except (duckdb.Error, led.LedgerError) as exc:
        return _fail(re.sub(r"\s*\n\s*", " ", str(exc)).strip(), 1)
