# hotdocs-criterion: sha256:e003d11cbe4320e54204441fbd98fd9d7ae9eca0bed58f95f4c37d84c114656c
import copy
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field

import claim_matcher


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run(source, content_hash, pass_no, digest):
    return {
        "run_id": run_id(source, content_hash, "m", "p", pass_no, digest),
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _evidence(source, start, end):
    return {
        "source_id": source,
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def _entity(etype, name, source, start, end):
    return {
        "kind": "entity",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source, start, end),
    }


def _relationship(etype, name, relation, ttype, tname, source, start, end):
    return {
        "kind": "relationship",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": ttype,
        "target_name": tname,
        "relation": relation,
        "evidence": _evidence(source, start, end),
    }


def _obs(run, fact):
    rid = run["run_id"]
    return {
        "observation_id": observation_id(rid, fact),
        "run_id": rid,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build():
    r1 = _run("s", "h", 1, "d1")
    r2 = _run("s", "h", 2, "d2")
    r3 = _run("s", "h0", 1, "d3")
    rt = _run("t", "h", 1, "d4")
    runs = [r1, r2, r3, rt]

    def ent(run, etype, name, start, end):
        return _obs(run, _entity(etype, name, run["source_id"], start, end))

    observations = [
        ent(r1, "open_question", "Alembic for CSV tables", 0, 60),  # e1
        ent(r2, "open_question", "Alembic for changing CSV files", 30, 60),  # e2
        ent(r3, "open_question", "Alembic for changing CSV files", 500, 540),  # e3
        _obs(r1, _relationship("open_question", "Alembic for CSV tables", "raised_by",
                               "person", "Ann", "s", 0, 60)),  # e4
        ent(r1, "risk", "Delay", 0, 60),  # e5
        ent(r2, "open_question", "Other question", 50, 80),  # e6
        ent(rt, "open_question", "Unrelated topic", 30, 60),  # e7
        ent(r1, "open_question", "Second topic", 0, 20),  # e8
        ent(r3, "open_question", "Stale topic", 0, 60),  # e9
        ent(r1, "decision", "Ship Friday", 100, 120),  # f1
        ent(r2, "decision", "Ship on Friday", 100, 118),  # f2
    ]
    return Ledger(runs=runs, observations=observations, events=[])


def test_canonicalize_entity_aliases():
    ledger = _build()
    runs_before = copy.deepcopy(ledger.runs)
    obs_before = copy.deepcopy(ledger.observations)

    result = claim_matcher.canonicalize(ledger, {"s": "h", "t": "h"}, model=None)

    assert list(field(result, "runs")) == runs_before
    assert list(field(result, "events")) == []
    out = list(field(result, "observations"))
    assert len(out) == 11
    for i, (o, inp) in enumerate(zip(out, obs_before)):
        assert field(o, "observation_id") == inp["observation_id"], i
        assert field(o, "run_id") == inp["run_id"], i
        assert field(o, "fact") == inp["fact"], i
        assert field(o, "message_id") == inp["message_id"], i
        assert field(o, "raw_claim_key") == inp["claim_key"], i

    e1, e2, e3, e4, e5, e6, e7, e8, e9, f1, f2 = out

    assert field(e1, "raw_claim_key") == "entity|open_question|alembic for csv tables"
    assert field(e1, "claim_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "target_key") is None

    assert field(e4, "claim_key") == (
        "relationship|open_question|alembic for changing csv files|raised_by|person|ann"
    )
    assert field(e4, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e4, "target_key") == "entity|person|ann"

    assert field(f2, "claim_key") == "entity|decision|ship friday"

    for o in (e2, e3, e5, e6, e7, e8, e9, f1):
        assert field(o, "claim_key") == field(o, "raw_claim_key")

    for inp in ledger.observations:
        assert "raw_claim_key" not in inp
    assert ledger.observations == obs_before


def test_same_span():
    def ev(start, end):
        return {"location": {"start": start, "end": end}}

    assert claim_matcher.same_span(ev(0, 10), ev(5, 20)) is True
    assert claim_matcher.same_span(ev(0, 10), ev(6, 20)) is False
    assert claim_matcher.same_span(ev(0, 10), ev(10, 20)) is False