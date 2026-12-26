"""Ledger Modeler: turns the fact ledger and the discrepancy detector's findings into tables."""

import importlib.util
import os
import sys
from pathlib import Path

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join", "claim_veto")

_DISCREPANCY_KINDS = ["unstable", "value_conflict", "superseded", "low_support", "dropped",
                      "contradiction", "cross_source"]
_STATUSES = ["open", "accepted", "resolved"]
_VETO_RULES = ["cooccur", "kind", "quote"]

# (table, fields as (name, type, nullable, accepted_values), primary key)
_TABLES = [
    ("extraction_run", [
        ("run_id", "string", False, None),
        ("kind", "string", False, None),
        ("source_id", "string", False, None),
        ("content_hash", "string", False, None),
        ("model_name", "string", False, None),
        ("prompt_version", "string", False, None),
        ("pass_no", "bigint", False, None),
        ("output_digest", "string", False, None),
        ("started_at", "timestamp_tz", False, None),
    ], ["run_id"]),
    ("observation", [
        ("observation_id", "string", False, None),
        ("run_id", "string", False, None),
        ("claim_key", "string", False, None),
        ("source_id", "string", False, None),
        ("message_id", "string", True, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("attribute", "string", True, None),
        ("value", "string", True, None),
        ("relation", "string", True, None),
        ("target_type", "string", True, None),
        ("target_name", "string", True, None),
        ("quote", "string", False, None),
        ("location", "string", False, None),
        ("confidence", "decimal(4,3)", False, None),
        ("claim_id", "string", True, None),
    ], ["observation_id"]),
    ("claim", [
        ("claim_key", "string", False, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("subject", "string", True, None),
        ("target_name", "string", True, None),
        ("current_value", "string", True, None),
        ("support", "bigint", False, None),
        ("runs", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
        ("claim_id", "string", True, None),
        ("group_id", "string", True, None),
    ], ["claim_key"]),
    ("claim_value", [
        ("claim_key", "string", False, None),
        ("value", "string", False, None),
        ("observations", "bigint", False, None),
        ("first_seen", "timestamp_tz", False, None),
        ("last_seen", "timestamp_tz", False, None),
    ], ["claim_key", "value"]),
    ("discrepancy", [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, _DISCREPANCY_KINDS),
        ("claim_key", "string", False, None),
        ("status", "string", False, _STATUSES),
        ("observed_values", "string", False, None),
        ("source_ids", "string", False, None),
        ("suggested_check", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ], ["discrepancy_id"]),
    ("discrepancy_observation", [
        ("discrepancy_id", "string", False, None),
        ("observation_id", "string", False, None),
    ], ["discrepancy_id", "observation_id"]),
    ("audit_event", [
        ("event_id", "string", False, None),
        ("occurred_at", "timestamp_tz", False, None),
        ("discrepancy_id", "string", False, None),
        ("action", "string", False, None),
        ("actor", "string", False, None),
        ("note", "string", True, None),
        ("value", "string", True, None),
        ("fingerprint", "string", True, None),
    ], ["event_id"]),
    ("open_discrepancy", [
        ("discrepancy_id", "string", False, None),
        ("kind", "string", False, None),
        ("entity_type", "string", False, None),
        ("entity_name", "string", False, None),
        ("subject", "string", True, None),
        ("target_name", "string", True, None),
        ("current_value", "string", True, None),
        ("observed_values", "string", False, None),
        ("support", "bigint", False, None),
        ("runs", "bigint", False, None),
        ("suggested_check", "string", False, None),
        ("evidence", "string", False, None),
        ("opened_at", "timestamp_tz", True, None),
    ], ["discrepancy_id"]),
    ("claim_join", [
        ("observation_id", "string", False, None),
        ("matched_observation_id", "string", False, None),
        ("claim_id", "string", False, None),
        ("claim_key", "string", False, None),
        ("wording", "string", False, None),
        ("matched_wording", "string", False, None),
        ("quote", "string", False, None),
        ("matched_quote", "string", False, None),
    ], ["observation_id"]),
    ("claim_veto", [
        ("claim_key", "string", False, None),
        ("other_claim_key", "string", False, None),
        ("rule", "string", False, _VETO_RULES),
        ("confidence", "double", False, None),
    ], ["claim_key", "other_claim_key"]),
]

# (from table, from field, to table)
_RELATIONSHIPS = [
    ("observation", "run_id", "extraction_run"),
    ("claim_value", "claim_key", "claim"),
    ("discrepancy", "claim_key", "claim"),
    ("discrepancy_observation", "discrepancy_id", "discrepancy"),
    ("discrepancy_observation", "observation_id", "observation"),
    ("open_discrepancy", "discrepancy_id", "discrepancy"),
    ("claim_join", "observation_id", "observation"),
    ("claim_join", "matched_observation_id", "observation"),
]


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _txt(v):
    if v is None:
        return None
    return str(v)


def _dep_dir(repo_root, slug):
    d = os.path.join(repo_root, "gen", slug)
    if os.path.isdir(d):
        return d
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent / "gen" / slug)
    return d


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    path = os.path.realpath(os.path.join(_dep_dir(repo_root, slug), name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _normalize(s):
    return " ".join(str(s).casefold().split())


def _fact_value(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def model_ledger(ledger, detection, *, reserved=(), joins=(), vetoes=(), repo_root="."):
    fpr = _load(repo_root, "fp-records")
    rl = _load(repo_root, "record-loader")

    # Names
    reserved_set = set(reserved)
    used = set()
    names = {}
    for fixed in FIXED:
        candidate = fixed
        n = 2
        while candidate in reserved_set or candidate in used:
            candidate = "%s_%d" % (fixed, n)
            n += 1
        used.add(candidate)
        names[fixed] = candidate

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    claims = list(_get(detection, "claims"))
    values = list(_get(detection, "values"))
    discrepancies = list(_get(detection, "discrepancies"))

    source_ids = sorted({_get(r, "source_id") for r in runs})

    # Model
    entity_types = []
    keys = {}
    for table, fields, pk in _TABLES:
        keys[table] = pk
        entity_types.append(fpr.EntityType(
            name=names[table],
            description=None,
            primary_key=list(pk),
            fields=[fpr.Field(name=f, type=t, nullable=nl, description=None,
                              accepted_values=(list(av) if av is not None else None))
                    for f, t, nl, av in fields],
            source_ids=list(source_ids),
        ))
    relationships = []
    for from_t, from_f, to_t in _RELATIONSHIPS:
        relationships.append(fpr.Relationship(
            name="%s_%s" % (names[from_t], from_f),
            from_entity=names[from_t],
            from_fields=[from_f],
            to_entity=names[to_t],
            to_fields=list(keys[to_t]),
            nullable=False,
        ))
    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)

    rows = {t: [] for t in FIXED}

    # extraction_run
    run_by_id = {}
    for r in runs:
        run_by_id[_get(r, "run_id")] = r
        rows["extraction_run"].append([
            _txt(_get(r, "run_id")), _txt(_get(r, "kind")), _txt(_get(r, "source_id")),
            _txt(_get(r, "content_hash")), _txt(_get(r, "model")), _txt(_get(r, "prompt_version")),
            _txt(_get(r, "pass_no")), _txt(_get(r, "output_digest")), _txt(_get(r, "started_at")),
        ])

    # observation
    obs_by_id = {}
    obs_info = {}
    for o in observations:
        fact = _get(o, "fact")
        ev = _get(fact, "evidence")
        loc = _get(ev, "location")
        location = "chars %s-%s" % (_get(loc, "start"), _get(loc, "end"))
        oid = _get(o, "observation_id")
        obs_by_id[oid] = o
        obs_info[oid] = {
            "source_id": _txt(_get(ev, "source_id")),
            "quote": _txt(_get(ev, "quote")),
            "location": location,
            "message_id": _txt(_get(o, "message_id")),
            "entity_name": _txt(_get(fact, "entity_name")),
        }
        rows["observation"].append([
            _txt(oid), _txt(_get(o, "run_id")), _txt(_get(o, "claim_key")),
            _txt(_get(ev, "source_id")), _txt(_get(o, "message_id")),
            _txt(_get(fact, "kind")), _txt(_get(fact, "entity_type")), _txt(_get(fact, "entity_name")),
            _txt(_get(fact, "attribute")), _fact_value(_get(fact, "value")),
            _txt(_get(fact, "relation")), _txt(_get(fact, "target_type")), _txt(_get(fact, "target_name")),
            _txt(_get(ev, "quote")), location, _txt(_get(ev, "confidence")),
            _txt(_get(o, "claim_id")),
        ])

    obs_by_key = {}
    for o in observations:
        obs_by_key.setdefault(_get(o, "claim_key"), []).append(o)

    # claim
    claim_by_key = {}
    for c in claims:
        key = _get(c, "claim_key")
        claim_by_key[key] = c
        key_obs = obs_by_key.get(key, [])
        first = key_obs[0] if key_obs else None
        rows["claim"].append([
            _txt(key), _txt(_get(c, "kind")), _txt(_get(c, "entity_type")), _txt(_get(c, "entity_name")),
            _txt(_get(c, "subject")), _txt(_get(c, "target_name")), _txt(_get(c, "current_value")),
            _txt(_get(c, "support")), _txt(_get(c, "runs")),
            _txt(_get(c, "first_seen")), _txt(_get(c, "last_seen")),
            _txt(_get(first, "claim_id")), _txt(_get(first, "group_id")),
        ])

    # claim_value
    for c in claims:
        key = _get(c, "claim_key")
        if _get(c, "kind") == "attribute":
            for v in values:
                if _get(v, "claim_key") == key:
                    rows["claim_value"].append([
                        _txt(key), _txt(_get(v, "value")), _txt(_get(v, "observations")),
                        _txt(_get(v, "first_seen")), _txt(_get(v, "last_seen")),
                    ])
        else:
            groups = {}
            for o in obs_by_key.get(key, []):
                name = _get(_get(o, "fact"), "entity_name")
                groups.setdefault(_normalize(name), []).append(o)
            for group in groups.values():
                times = [_get(run_by_id[_get(o, "run_id")], "started_at") for o in group]
                rows["claim_value"].append([
                    _txt(key), _txt(_get(_get(group[0], "fact"), "entity_name")), str(len(group)),
                    _txt(min(times)), _txt(max(times)),
                ])

    # discrepancy, discrepancy_observation, open_discrepancy
    for d in discrepancies:
        observed = " / ".join(str(v) for v in _get(d, "values"))
        oids = list(_get(d, "observation_ids"))
        rows["discrepancy"].append([
            _txt(_get(d, "discrepancy_id")), _txt(_get(d, "kind")), _txt(_get(d, "claim_key")),
            _txt(_get(d, "status")), observed, ", ".join(str(s) for s in _get(d, "source_ids")),
            _txt(_get(d, "suggested_check")), _txt(_get(d, "opened_at")),
        ])
        for oid in oids:
            rows["discrepancy_observation"].append([_txt(_get(d, "discrepancy_id")), _txt(oid)])
        if _get(d, "status") == "open":
            c = claim_by_key[_get(d, "claim_key")]
            lines = []
            for oid in oids:
                info = obs_info[oid]
                if info["message_id"]:
                    where = "message %s" % info["message_id"]
                else:
                    where = info["location"]
                lines.append('%s [%s]: "%s"' % (info["source_id"], where, info["quote"]))
            rows["open_discrepancy"].append([
                _txt(_get(d, "discrepancy_id")), _txt(_get(d, "kind")),
                _txt(_get(c, "entity_type")), _txt(_get(c, "entity_name")),
                _txt(_get(c, "subject")), _txt(_get(c, "target_name")), _txt(_get(c, "current_value")),
                observed, _txt(_get(c, "support")), _txt(_get(c, "runs")),
                _txt(_get(d, "suggested_check")), "\n".join(lines), _txt(_get(d, "opened_at")),
            ])

    # audit_event
    for e in events:
        rows["audit_event"].append([
            _txt(_get(e, "event_id")), _txt(_get(e, "at")), _txt(_get(e, "discrepancy_id")),
            _txt(_get(e, "action")), _txt(_get(e, "actor")), _txt(_get(e, "note")),
            _txt(_get(e, "value")), _txt(_get(e, "fingerprint")),
        ])

    # claim_join
    for j in joins:
        oid = _get(j, "observation_id")
        mid = _get(j, "matched")
        if _get(j, "rule") == "match" and oid in obs_by_id and mid in obs_by_id:
            a = obs_info[oid]
            b = obs_info[mid]
            rows["claim_join"].append([
                _txt(oid), _txt(mid), _txt(_get(j, "claim_id")), _txt(_get(j, "claim_key")),
                a["entity_name"], b["entity_name"], a["quote"], b["quote"],
            ])

    # claim_veto
    seen = set()
    for v in vetoes:
        pair = (_get(v, "claim_key"), _get(v, "other_claim_key"))
        if pair in seen:
            continue
        seen.add(pair)
        rows["claim_veto"].append([
            _txt(pair[0]), _txt(pair[1]), _txt(_get(v, "rule")), _txt(_get(v, "confidence")),
        ])

    batches = []
    for table, fields, _pk in _TABLES:
        batches.append(rl.RowBatch(
            entity=names[table],
            columns=[f[0] for f in fields],
            types=[f[1] for f in fields],
            rows=rows[table],
            provenance=[],
        ))
    return model, batches
