# hotdocs-criterion: sha256:1c93151503443069f157e9d556e1a17cc931c6de80c6630a38cb49d68e7af1a1
import json
import os
from dataclasses import dataclass, field as dc_field
from pathlib import Path

import pytest

import claim_identity


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def entity_fact(name):
    return {
        "kind": "entity",
        "entity_type": "project",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 5},
            "quote": name,
            "confidence": 1.0,
        },
    }


def build_ledger(name, key):
    runs = []
    observations = []
    for n in (1, 2):
        rid = "r" + str(n)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "hash" + str(n),
            "model": "model",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": "digest" + str(n),
            "started_at": "2026-01-0" + str(n) + "T00:00:00Z",
        })
        observations.append({
            "observation_id": "o" + str(n),
            "run_id": rid,
            "claim_key": key,
            "fact": entity_fact(name),
            "message_id": None,
        })
    return Ledger(runs=runs, observations=observations, events=[])


def dump(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def test_ac_cid_008_bad_middle_line_refused(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    key = "entity|project|alpha"
    ledger = build_ledger("Alpha", key)
    c1 = claim_identity.claim_id("o1")
    rec1 = {"observation_id": "o1", "claim_id": c1, "claim_key": key, "rule": "new", "matched": None}
    rec2 = {"observation_id": "o2", "claim_id": c1, "claim_key": key, "rule": "key", "matched": "o1"}
    content = dump(rec1) + '{"observation_id": "o2", "claim_id": "c2"}' + "\n" + dump(rec2)
    path = os.path.join(str(d), "claims.jsonl")
    with open(path, "wb") as fh:
        fh.write(content.encode("utf-8"))
    before = Path(path).read_bytes()

    with pytest.raises(claim_identity.RegistryError) as info:
        claim_identity.assign(ledger, str(d))

    expected = (
        "cannot read " + path + " line 2: not a claim record; restore it "
        "from a backup or remove the file to number the claims afresh"
    )
    assert str(info.value) == expected
    assert Path(path).read_bytes() == before


def test_ac_cid_008_cut_off_last_line_registered_again(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    key = "entity|project|café alpha"
    ledger = build_ledger("Café Alpha", key)
    c1 = claim_identity.claim_id("o1")
    rec1 = {"observation_id": "o1", "claim_id": c1, "claim_key": key, "rule": "new", "matched": None}
    rec2 = {"observation_id": "o2", "claim_id": c1, "claim_key": key, "rule": "key", "matched": "o1"}
    path = os.path.join(str(d), "claims.jsonl")
    with open(path, "wb") as fh:
        fh.write(dump(rec1)[:-1].encode("utf-8"))

    result = claim_identity.assign(ledger, str(d))

    text = Path(path).read_bytes().decode("utf-8")
    assert text == dump(rec1) + dump(rec2)
    assert len(text.splitlines()) == 2
    assert "entity|project|café alpha" in text
    assert "\\u00e9" not in text
    ids = field(result, "ids")
    assert ids["o1"] == c1
    assert ids["o2"] == c1


def attribute_obs(oid, run, key, location):
    return {
        "observation_id": oid,
        "run_id": run,
        "claim_key": key,
        "fact": {
            "kind": "attribute",
            "entity_type": "project",
            "entity_name": "Alpha",
            "attribute": "cost",
            "value": "10",
            "value_type": "string",
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": {
                "source_id": "s",
                "location": location,
                "quote": "10",
                "confidence": 1.0,
            },
        },
        "message_id": None,
    }


def test_ac_cid_008_score_spans():
    sources = {"rx": "s", "ry": "s"}
    y = attribute_obs("y", "ry", "k2", {"start": 0, "end": 5})
    x = attribute_obs("x", "rx", "k1", {"start": 0, "end": 5})
    assert claim_identity.score(x, y, sources) == 4
    x2 = attribute_obs("x", "rx", "k1", {"start": 0, "end": None})
    assert claim_identity.score(x2, y, sources) == 3