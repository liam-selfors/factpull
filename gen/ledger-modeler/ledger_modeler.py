"""Ledger Modeler: turns the fact ledger and the detector's findings into tables."""

import importlib.util
import os
import sys

FIXED = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
         "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join", "claim_veto")

_S = "string"
_B = "bigint"
_T = "timestamp_tz"

_DISCREPANCY_KINDS = ["unstable", "value_conflict", "superseded", "low_support", "dropped",
                      "contradiction", "cross_source", "correction_conflict"]
_STATUSES = ["open", "accepted", "resolved"]
_VETO_RULES = ["cooccur", "kind", "quote"]

# (name, type, nullable, accepted_values), key fields
_TABLES = [
    ([("run_id", _S, False, None), ("kind", _S, False, None), ("source_id", _S, False, None),
      ("content_hash", _S, False, None), ("model_name", _S, False, None),
      ("prompt_version", _S, False, None), ("pass_no", _B, False, None),
      ("output_digest", _S, False, None), ("started_at", _T, False, None)],
     ["run_id"]),
    ([("observation_id", _S, False, None), ("run_id", _S, False, None), ("claim_key", _S, False, None),
      ("source_id", _S, False, None), ("message_id", _S, True, None), ("kind", _S, False, None),
      ("entity_type", _S, False, None), ("entity_name", _S, False, None),
      ("attribute", _S, True, None), ("value", _S, True, None), ("relation", _S, True, None),
      ("target_type", _S, True, None), ("target_name", _S, True, None), ("quote", _S, False, None),
      ("location", _S, False, None), ("confidence", "decimal(4,3)", False, None),
      ("claim_id", _S, True, None), ("stated_value", _S, True, None),
      ("correction_id", _S, True, None), ("entered_by", _S, True, None)],
     ["observation_id"]),
    ([("claim_key", _S, False, None), ("kind", _S, False, None), ("entity_type", _S, False, None),
      ("entity_name", _S, False, None), ("subject", _S, True, None), ("target_name", _S, True, None),
      ("current_value", _S, True, None), ("support", _B, False, None), ("runs", _B, False, None),
      ("first_seen", _T, False, None), ("last_seen", _T, False, None),
      ("claim_id", _S, True, None), ("group_id", _S, True, None), ("entered", _B, False, None)],
     ["claim_key"]),
    ([("claim_key", _S, False, None), ("value", _S, False, None), ("observations", _B, False, None),
      ("first_seen", _T, False, None), ("last_seen", _T, False, None)],
     ["claim_key", "value"]),
    ([("discrepancy_id", _S, False, None), ("kind", _S, False, _DISCREPANCY_KINDS),
      ("claim_key", _S, False, None), ("status", _S, False, _STATUSES),
      ("observed_values", _S, False, None), ("source_ids", _S, False, None),
      ("suggested_check", _S, False, None), ("opened_at", _T, True, None)],
     ["discrepancy_id"]),
    ([("discrepancy_id", _S, False, None), ("observation_id", _S, False, None)],
     ["discrepancy_id", "observation_id"]),
    ([("event_id", _S, False, None), ("occurred_at", _T, False, None),
      ("discrepancy_id", _S, False, None), ("action", _S, False, None), ("actor", _S, False, None),
      ("note", _S, True, None), ("value", _S, True, None), ("fingerprint", _S, True, None)],
     ["event_id"]),
    ([("discrepancy_id", _S, False, None), ("kind", _S, False, None), ("entity_type", _S, False, None),
      ("entity_name", _S, False, None), ("subject", _S, True, None), ("target_name", _S, True, None),
      ("current_value", _S, True, None), ("observed_values", _S, False, None),
      ("support", _B, False, None), ("runs", _B, False, None), ("suggested_check", _S, False, None),
      ("evidence", _S, False, None), ("opened_at", _T, True, None)],
     ["discrepancy_id"]),
    ([("observation_id", _S, False, None), ("matched_observation_id", _S, False, None),
      ("claim_id", _S, False, None), ("claim_key", _S, False, None), ("wording", _S, False, None),
      ("matched_wording", _S, False, None), ("quote", _S, False, None),
      ("matched_quote", _S, False, None)],
     ["observation_id"]),
    ([("claim_key", _S, False, None), ("other_claim_key", _S, False, None),
      ("rule", _S, False, _VETO_RULES), ("confidence", "double", False, None)],
     ["claim_key", "other_claim_key"]),
]

# (from table index, from field, to table index)
_RELATIONSHIPS = [
    (1, "run_id", 0),
    (3, "claim_key", 2),
    (4, "claim_key", 2),
    (5, "discrepancy_id", 4),
    (5, "observation_id", 1),
    (7, "discrepancy_id", 4),
    (8, "observation_id", 1),
    (8, "matched_observation_id", 1),
]


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    for d in [here] + [os.path.dirname(here)]:
        pass
    d = here
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _cell(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _normalize(s):
    return " ".join(s.casefold().split())


def _names(reserved):
    used = set(reserved)
    final = []
    for name in FIXED:
        candidate = name
        n = 2
        while candidate in used:
            candidate = "%s_%d" % (name, n)
            n += 1
        used.add(candidate)
        final.append(candidate)
    return final


def model_ledger(ledger, detection, *, reserved=(), joins=(), vetoes=(), repo_root="."):
    fpr = _load("fp-records", repo_root)
    rl = _load("record-loader", repo_root)

    names = _names(reserved)
    runs = list(ledger.runs)
    observations = list(ledger.observations)
    events = list(ledger.events)
    claims = list(detection.claims)
    values = list(detection.values)
    discrepancies = list(detection.discrepancies)

    source_ids = sorted({r["source_id"] for r in runs})

    entity_types = []
    for i, (fields, key) in enumerate(_TABLES):
        entity_types.append(fpr.EntityType(
            name=names[i],
            description=None,
            primary_key=list(key),
            fields=[fpr.Field(name=f, type=t, nullable=nl,
                              accepted_values=(list(av) if av is not None else None))
                    for f, t, nl, av in fields],
            source_ids=list(source_ids),
        ))
    relationships = []
    for frm, field, to in _RELATIONSHIPS:
        relationships.append(fpr.Relationship(
            name="%s_%s" % (names[frm], field),
            from_entity=names[frm],
            from_fields=[field],
            to_entity=names[to],
            to_fields=list(_TABLES[to][1]),
            nullable=False,
        ))
    model = fpr.LogicalModel(entity_types=entity_types, relationships=relationships)

    # extraction_run
    run_rows = []
    started = {}
    for r in runs:
        started[r["run_id"]] = r["started_at"]
        run_rows.append([_cell(r["run_id"]), _cell(r["kind"]), _cell(r["source_id"]),
                         _cell(r["content_hash"]), _cell(r["model"]), _cell(r["prompt_version"]),
                         _cell(r["pass_no"]), _cell(r["output_digest"]), _cell(r["started_at"])])

    # observation
    obs_rows = []
    obs_by_id = {}
    for o in observations:
        fact = o["fact"]
        ev = fact["evidence"]
        loc = ev.get("location") or {}
        if loc.get("start") is None:
            location = "entered by %s" % o.get("entered_by")
        else:
            location = "chars %s-%s" % (loc["start"], loc["end"])
        row = [_cell(o["observation_id"]), _cell(o["run_id"]), _cell(o["claim_key"]),
               _cell(ev["source_id"]), _cell(o.get("message_id")), _cell(fact["kind"]),
               _cell(fact["entity_type"]), _cell(fact["entity_name"]), _cell(fact.get("attribute")),
               _cell(fact.get("value")), _cell(fact.get("relation")), _cell(fact.get("target_type")),
               _cell(fact.get("target_name")), _cell(ev["quote"]), location,
               _cell(ev["confidence"]), _cell(o.get("claim_id")), _cell(o.get("stated_value")),
               _cell(o.get("correction_id")), _cell(o.get("entered_by"))]
        obs_rows.append(row)
        obs_by_id[o["observation_id"]] = (o, row)

    # claim
    first_obs = {}
    obs_by_key = {}
    for o in observations:
        first_obs.setdefault(o["claim_key"], o)
        obs_by_key.setdefault(o["claim_key"], []).append(o)
    claim_rows = []
    claim_by_key = {}
    for c in claims:
        first = first_obs.get(c.claim_key, {})
        claim_by_key[c.claim_key] = c
        claim_rows.append([_cell(c.claim_key), _cell(c.kind), _cell(c.entity_type),
                           _cell(c.entity_name), _cell(c.subject), _cell(c.target_name),
                           _cell(c.current_value), _cell(c.support), _cell(c.runs),
                           _cell(c.first_seen), _cell(c.last_seen),
                           _cell(first.get("claim_id")), _cell(first.get("group_id")),
                           _cell(getattr(c, "entered", 0))])

    # claim_value
    value_rows = []
    for c in claims:
        if c.kind == "attribute":
            for v in values:
                if v.claim_key == c.claim_key:
                    value_rows.append([_cell(v.claim_key), _cell(v.value), _cell(v.observations),
                                       _cell(v.first_seen), _cell(v.last_seen)])
        else:
            groups = {}
            for o in obs_by_key.get(c.claim_key, []):
                groups.setdefault(_normalize(o["fact"]["entity_name"]), []).append(o)
            for group in groups.values():
                times = [started[o["run_id"]] for o in group]
                value_rows.append([_cell(c.claim_key), _cell(group[0]["fact"]["entity_name"]),
                                   _cell(len(group)), _cell(min(times)), _cell(max(times))])

    # discrepancy, discrepancy_observation, open_discrepancy
    disc_rows = []
    disc_obs_rows = []
    open_rows = []
    for d in discrepancies:
        observed = " / ".join(str(v) for v in d.values)
        disc_rows.append([_cell(d.discrepancy_id), _cell(d.kind), _cell(d.claim_key), _cell(d.status),
                          observed, ", ".join(d.source_ids), _cell(d.suggested_check),
                          _cell(d.opened_at)])
        for oid in d.observation_ids:
            disc_obs_rows.append([_cell(d.discrepancy_id), _cell(oid)])
        if d.status == "open":
            c = claim_by_key[d.claim_key]
            lines = []
            for oid in d.observation_ids:
                o, row = obs_by_id[oid]
                where = ("message %s" % row[4]) if row[4] is not None else row[14]
                lines.append('%s [%s]: "%s"' % (row[3], where, row[13]))
            open_rows.append([_cell(d.discrepancy_id), _cell(d.kind), _cell(c.entity_type),
                              _cell(c.entity_name), _cell(c.subject), _cell(c.target_name),
                              _cell(c.current_value), observed, _cell(c.support), _cell(c.runs),
                              _cell(d.suggested_check), "\n".join(lines), _cell(d.opened_at)])

    # audit_event
    event_rows = []
    for e in events:
        event_rows.append([_cell(e["event_id"]), _cell(e["at"]), _cell(e["discrepancy_id"]),
                           _cell(e["action"]), _cell(e["actor"]), _cell(e["note"]),
                           _cell(e["value"]), _cell(e["fingerprint"])])

    # claim_join
    join_rows = []
    for j in joins:
        if j["rule"] == "match" and j["observation_id"] in obs_by_id and j["matched"] in obs_by_id:
            o = obs_by_id[j["observation_id"]][0]
            m = obs_by_id[j["matched"]][0]
            join_rows.append([_cell(j["observation_id"]), _cell(j["matched"]), _cell(j["claim_id"]),
                              _cell(j["claim_key"]), _cell(o["fact"]["entity_name"]),
                              _cell(m["fact"]["entity_name"]), _cell(o["fact"]["evidence"]["quote"]),
                              _cell(m["fact"]["evidence"]["quote"])])

    # claim_veto
    veto_rows = []
    seen = set()
    for v in vetoes:
        pair = (v["claim_key"], v["other_claim_key"])
        if pair in seen:
            continue
        seen.add(pair)
        veto_rows.append([_cell(v["claim_key"]), _cell(v["other_claim_key"]), _cell(v["rule"]),
                          _cell(v["confidence"])])

    all_rows = [run_rows, obs_rows, claim_rows, value_rows, disc_rows, disc_obs_rows,
                event_rows, open_rows, join_rows, veto_rows]
    batches = []
    for i, (fields, _key) in enumerate(_TABLES):
        batches.append(rl.RowBatch(
            entity=names[i],
            columns=[f[0] for f in fields],
            types=[f[1] for f in fields],
            rows=all_rows[i],
            provenance=[],
        ))
    return model, batches
