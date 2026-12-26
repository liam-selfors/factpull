# hotdocs-criterion: sha256:10cfc25e2f78673b6a00e884d72be4af8b568db97666ff01f97d3eb20ef17000
import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import correction_ledger


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_gen():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    cand = Path(os.getcwd()) / "gen"
    if cand.is_dir():
        return cand
    return None


GEN = _find_gen()


def _apply_kwargs():
    if GEN is not None:
        return {"repo_root": str(GEN.parent)}
    return {}


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    if GEN is None:
        return _LocalLedger
    base = GEN / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _LocalLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _norm(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def attr_key(entity_type, entity_name, attribute):
    return "|".join(["attribute", entity_type, _norm(entity_name), _norm(attribute)])


KEY = "attribute|contract|alder|value"

TARGET = {
    "kind": "statement",
    "source_id": "b.eml",
    "claim_id": "c1",
    "message_id": "m2",
    "stated_value": "10000",
    "quote": "The Alder contract is 10,000.",
}

CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def make_fact(source, attribute, value, quote, confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source,
            "location": None,
            "quote": quote,
            "confidence": confidence,
        },
    }


def make_obs(oid, run_id, source, message_id, claim_id, attribute, value, quote):
    f = make_fact(source, attribute, value, quote)
    return {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": attr_key("contract", "Alder", attribute),
        "fact": f,
        "message_id": message_id,
        "claim_id": claim_id,
    }


def make_run(run_id, source, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source,
        "content_hash": content_hash,
        "model": "model-1",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "digest-" + run_id,
        "started_at": "2026-12-01T00:00:00Z",
    }


def build(ob_value="10000", with_ob=True, with_o0=False):
    Ledger = _ledger_class()
    runs = [make_run("ra", "a.eml", "ha"), make_run("rb", "b.eml", "hb")]
    oa = make_obs("oa", "ra", "a.eml", "m1", "c0", "value", "1000", "Alder is 1,000.")
    ob = make_obs("ob", "rb", "b.eml", "m2", "c1", "value", ob_value, "The Alder contract is 10,000.")
    oc = make_obs("oc", "rb", "b.eml", "m2", "c2", "deposit", "10000", "The Alder contract is 10,000.")
    od = make_obs("od", "rb", "b.eml", "m3", "c1", "value", "10000", "Still 10,000 as far as I know.")
    obs = []
    o0 = None
    if with_o0:
        o0 = make_obs("o0", "ra", "a.eml", "m0", "c1", "price", "900", "Alder price was 900.")
        obs.append(o0)
    obs.append(oa)
    if with_ob:
        obs.append(ob)
    obs.extend([oc, od])
    ledger = Ledger(runs=runs, observations=obs, events=[])
    return ledger, {"oa": oa, "ob": ob, "oc": oc, "od": od, "o0": o0}


def record_c(verb="source_wrong", value="1000", action="corrected"):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": action,
        "actor": "person:liam",
        "note": "per invoice",
        "verb": verb,
        "target": dict(TARGET),
        "value": value,
    }


def run_apply(ledger, records):
    before_ledger = copy.deepcopy(
        (list(ledger.runs), list(ledger.observations), list(ledger.events))
    )
    before_records = copy.deepcopy(records)
    current = dict(CURRENT)
    result = correction_ledger.apply(ledger, current, records, **_apply_kwargs())
    assert (list(ledger.runs), list(ledger.observations), list(ledger.events)) == before_ledger
    assert records == before_records
    assert current == CURRENT
    return result


def by_id(observations):
    return {field(o, "observation_id"): o for o in observations}


def _single_status(result):
    statuses = list(field(result, "statuses"))
    assert len(statuses) == 1
    return statuses[0]


def test_source_wrong_applies_to_named_statement_only():
    ledger, o = build()
    c = record_c()
    result = run_apply(ledger, [c])
    expected_ob = copy.deepcopy(o["ob"])
    expected_ob["fact"]["value"] = "1000"
    expected_ob["stated_value"] = "10000"
    expected_ob["correction_id"] = "x1"
    assert list(field(result, "observations")) == [o["oa"], expected_ob, o["oc"], o["od"]]
    assert list(field(result, "statuses")) == [correction_ledger.status_row(c, "applied", None)]
    assert dict(field(result, "notes")) == {KEY: "source corrected: x1"}


def test_source_now_agrees():
    ledger, o = build(ob_value="1000")
    result = run_apply(ledger, [record_c()])
    s = _single_status(result)
    assert field(s, "status") == "not_applied"
    assert field(s, "reason") == "source_now_agrees"
    assert by_id(field(result, "observations"))["ob"] == o["ob"]


def test_source_now_states_other_value():
    ledger, o = build(ob_value="12000")
    result = run_apply(ledger, [record_c()])
    s = _single_status(result)
    assert field(s, "status") == "not_applied"
    assert field(s, "reason") == "source_now_states 12000"
    assert by_id(field(result, "observations"))["ob"] == o["ob"]


def test_statement_gone():
    ledger, o = build(with_ob=False)
    result = run_apply(ledger, [record_c()])
    s = _single_status(result)
    assert field(s, "status") == "not_applied"
    assert field(s, "reason") == "statement_gone"


def test_withdrawn():
    ledger, o = build()
    c = record_c()
    w = record_c(action="withdrawn")
    w["at"] = "2026-12-26T12:00:00Z"
    w["note"] = "withdrawn"
    result = run_apply(ledger, [c, w])
    s = _single_status(result)
    assert field(s, "correction_id") == "x1"
    assert field(s, "status") == "withdrawn"
    assert by_id(field(result, "observations"))["ob"] == o["ob"]


def test_disputed():
    ledger, o = build(with_o0=True)
    c = record_c()
    d_target = {
        "quote": "The Alder contract is 10,000.",
        "stated_value": "10000",
        "message_id": "m2",
        "claim_id": "c1",
        "source_id": "b.eml",
        "kind": "statement",
    }
    d = {
        "correction_id": "x2",
        "at": "2026-12-26T11:00:00Z",
        "action": "corrected",
        "actor": "person:bo",
        "note": "per contract",
        "verb": "source_wrong",
        "target": d_target,
        "value": "1200",
    }
    result = run_apply(ledger, [c, d])
    observations = list(field(result, "observations"))
    assert by_id(observations)["ob"] == o["ob"]
    assert observations == [o["o0"], o["oa"], o["ob"], o["oc"], o["od"]]
    statuses = list(field(result, "statuses"))
    assert [field(s, "correction_id") for s in statuses] == ["x1", "x2"]
    assert [field(s, "status") for s in statuses] == ["disputed", "disputed"]
    assert list(field(result, "disputes")) == [
        {
            "claim_key": KEY,
            "source_id": "b.eml",
            "corrections": [
                {
                    "correction_id": "x1",
                    "actor": "person:liam",
                    "at": "2026-12-26T10:00:00Z",
                    "note": "per invoice",
                    "value": "1000",
                },
                {
                    "correction_id": "x2",
                    "actor": "person:bo",
                    "at": "2026-12-26T11:00:00Z",
                    "note": "per contract",
                    "value": "1200",
                },
            ],
        }
    ]


def test_not_a_fact():
    ledger, o = build()
    c = record_c(verb="not_a_fact", value=None)
    result = run_apply(ledger, [c])
    observations = list(field(result, "observations"))
    ids = [field(x, "observation_id") for x in observations]
    assert "ob" not in ids
    assert observations[0] == o["oa"]
    assert dict(field(result, "notes")) == {KEY: "not a fact: x1"}
    s = _single_status(result)
    assert field(s, "status") == "applied"


def test_missing_adds_run_and_observation():
    ledger, o = build()
    m = {
        "correction_id": "x3",
        "at": "2026-12-26T13:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "left out",
        "verb": "missing",
        "target": {
            "kind": "missing",
            "source_id": "a.eml",
            "message_id": "m1",
            "quote": "and 1,500 for phase two",
            "entity_type": "contract",
            "entity_name": "Alder",
            "attribute": "phase_two_value",
        },
        "value": "1500",
    }
    result = run_apply(ledger, [m])
    runs = list(field(result, "runs"))
    assert runs[-1] == {
        "run_id": "correction:x3",
        "kind": "correction",
        "source_id": "a.eml",
        "content_hash": "ha",
        "model": None,
        "prompt_version": None,
        "pass_no": 1,
        "output_digest": None,
        "started_at": "2026-12-26T13:00:00Z",
    }
    last = list(field(result, "observations"))[-1]
    assert field(last, "observation_id") == "correction:x3"
    assert field(last, "run_id") == "correction:x3"
    assert field(last, "claim_key") == "attribute|contract|alder|phase_two_value"
    assert field(last, "entered_by") == "person:liam"
    assert field(last, "correction_id") == "x3"
    assert field(last, "message_id") == "m1"
    f = field(last, "fact")
    assert field(f, "kind") == "attribute"
    assert field(f, "entity_type") == "contract"
    assert field(f, "entity_name") == "Alder"
    assert field(f, "attribute") == "phase_two_value"
    assert field(f, "value") == "1500"
    s = _single_status(result)
    assert field(s, "correction_id") == "x3"
    assert field(s, "status") == "applied"