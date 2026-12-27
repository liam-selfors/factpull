# hotdocs-criterion: sha256:088a18281b79359f8a57fb1aab8e592e8926330616c4ca1a84f10bb03dc90fbd
import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_gen():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        return cwd_gen
    return None


def _repo_root():
    gen = _find_gen()
    if gen is not None:
        return str(gen.parent)
    return "."


def _load_fact_ledger():
    gen = _find_gen()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    )


def _make_ledger(runs, observations):
    fl = _load_fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        return fl.Ledger(runs=runs, observations=observations, events=[])
    return _LocalLedger(runs=runs, observations=observations, events=[])


STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def make_run(run_id, source_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": STARTED,
    }


def make_fact(entity_type, name, attribute, value, quote, source_id):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": quote, "confidence": 0.9},
    }


def make_obs(obs_id, run_id, message_id, claim_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
        "claim_id": claim_id,
    }


def build(ob_value="10000", ob_quote="The Alder contract is 10,000.", include_ob=True):
    runs = [
        make_run("ra", "a.eml", "ha", 1),
        make_run("rb", "b.eml", "hb", 1),
        make_run("rb2", "b.eml", "hb", 2),
    ]
    oa = make_obs("oa", "ra", "m1", "c0",
                  make_fact("contract", "Alder", "value", "1000", "Alder is 1,000.", "a.eml"))
    ob = make_obs("ob", "rb", "m2", "c1",
                  make_fact("contract", "Alder", "value", ob_value, ob_quote, "b.eml"))
    oc = make_obs("oc", "rb", "m2", "c2",
                  make_fact("contract", "Alder", "deposit", "10000", "The Alder contract is 10,000.", "b.eml"))
    od = make_obs("od", "rb", "m3", "c1",
                  make_fact("contract", "Alder", "value", "10000", "Still 10,000 as far as I know.", "b.eml"))
    ob2 = make_obs("ob2", "rb2", "m2", "c9",
                   make_fact("project", "alder", "Value", ob_value, ob_quote, "b.eml"))
    if include_ob:
        observations = [oa, ob, oc, od, ob2]
    else:
        observations = [oa, oc, od]
    ledger = _make_ledger(runs, observations)
    return ledger, {
        "oa": copy.deepcopy(oa),
        "ob": copy.deepcopy(ob),
        "oc": copy.deepcopy(oc),
        "od": copy.deepcopy(od),
        "ob2": copy.deepcopy(ob2),
    }


def make_record(entity_type=None):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "The Alder contract is 10,000.",
            "stated_value": "10000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": entity_type,
        },
    }


def corrected_variants(obs, value, stated_value, cid):
    a = copy.deepcopy(obs)
    a["fact"]["value"] = value
    a["stated_value"] = stated_value
    a["correction_id"] = cid
    b = copy.deepcopy(obs)
    b["fact"]["value"] = value
    b["fact"]["stated_value"] = stated_value
    b["fact"]["correction_id"] = cid
    return [a, b]


def run_apply(ledger, records):
    return correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=_repo_root())


def test_source_wrong_corrects_every_pass_reading_of_the_sentence():
    ledger, o = build()
    before = copy.deepcopy(ledger.observations)
    record = make_record()
    applied = run_apply(ledger, [copy.deepcopy(record)])

    result = list(field(applied, "observations"))
    assert len(result) == 5
    assert result[0] == o["oa"]
    assert result[1] in corrected_variants(o["ob"], "1000", "10000", "x1")
    assert result[2] == o["oc"]
    assert result[3] == o["od"]
    assert result[4] in corrected_variants(o["ob2"], "1000", "10000", "x1")

    assert list(field(applied, "statuses")) == [correction_ledger.status_row(record, "applied", None)]
    assert dict(field(applied, "notes")) == {
        "attribute|contract|alder|value": "source corrected: x1",
        "attribute|project|alder|value": "source corrected: x1",
    }
    assert ledger.observations == before


def test_entity_type_in_target_limits_to_that_type():
    ledger, o = build()
    record = make_record(entity_type="contract")
    applied = run_apply(ledger, [record])
    result = list(field(applied, "observations"))
    assert len(result) == 5
    assert result[0] == o["oa"]
    assert result[1] in corrected_variants(o["ob"], "1000", "10000", "x1")
    assert result[2] == o["oc"]
    assert result[3] == o["od"]
    assert result[4] == o["ob2"]


def test_source_now_agrees():
    ledger, o = build(ob_value="1000", ob_quote="The Alder contract is 1,000.")
    record = make_record()
    applied = run_apply(ledger, [record])
    result = list(field(applied, "observations"))
    assert result == [o["oa"], o["ob"], o["oc"], o["od"], o["ob2"]]
    assert list(field(applied, "statuses")) == [
        correction_ledger.status_row(record, "not_applied", "source_now_agrees")
    ]


def test_source_now_states_another_value():
    ledger, o = build(ob_value="12000")
    record = make_record()
    applied = run_apply(ledger, [record])
    result = list(field(applied, "observations"))
    assert result == [o["oa"], o["ob"], o["oc"], o["od"], o["ob2"]]
    assert list(field(applied, "statuses")) == [
        correction_ledger.status_row(record, "not_applied", "source_now_states 12000")
    ]


def test_statement_gone():
    ledger, o = build(include_ob=False)
    record = make_record()
    applied = run_apply(ledger, [record])
    result = list(field(applied, "observations"))
    assert result == [o["oa"], o["oc"], o["od"]]
    assert list(field(applied, "statuses")) == [
        correction_ledger.status_row(record, "not_applied", "statement_gone")
    ]


def test_withdrawn_correction_changes_nothing():
    ledger, o = build()
    record = make_record()
    withdrawn = copy.deepcopy(record)
    withdrawn["action"] = "withdrawn"
    withdrawn["at"] = "2026-12-26T11:00:00Z"
    applied = run_apply(ledger, [record, withdrawn])
    result = list(field(applied, "observations"))
    assert result == [o["oa"], o["ob"], o["oc"], o["od"], o["ob2"]]
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "correction_id") == "x1"
    assert field(statuses[0], "status") == "withdrawn"