# hotdocs-criterion: sha256:f9d1b88786fda13f0eac9591f5e76a08e41824bb85250ef46b7bb5e95b583ca5
"""AC-CORR-002: apply corrects every pass's reading of a statement, and gives
each correction its status and reason (R-CORR-002)."""

import copy
import dataclasses
import hashlib
import importlib.util
import json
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_cls():
    """The fact-ledger Ledger class, found as dependency loading finds it;
    a dataclass with the same fields when it cannot be loaded."""
    try:
        mod = "fact_ledger"
        slug = "fact-ledger"
        bases = [Path.cwd() / "gen" / slug]
        for p in Path(correction_ledger.__file__).resolve().parents:
            if p.name == "gen":
                bases.append(p / slug)
                break
        path = None
        for base in bases:
            flat = base / (mod + ".py")
            pkg = base / mod / "__init__.py"
            if flat.is_file():
                path = flat
                break
            if pkg.is_file():
                path = pkg
                break
        if path is None:
            return _FallbackLedger
        path = path.resolve()
        existing = sys.modules.get(mod)
        f = getattr(existing, "__file__", None) if existing is not None else None
        if f and Path(f).resolve() == path:
            module = existing
        else:
            module = load_module(str(path), mod)
        return getattr(module, "Ledger", _FallbackLedger)
    except Exception:
        return _FallbackLedger


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join([
        "attribute",
        fact["entity_type"],
        normalize(fact["entity_name"]),
        normalize(fact["attribute"]),
    ])


def _run_id(source, chash, model, pv, pass_no, digest):
    raw = "|".join([source, chash, model, pv, str(pass_no), digest])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    raw = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a.eml": "ha", "b.eml": "hb"}
_MISSING = object()


def make_run(source, chash, pass_no):
    rid = _run_id(source, chash, "m", "p", pass_no, "digest")
    return {
        "run_id": rid,
        "kind": "extraction",
        "source_id": source,
        "content_hash": chash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest",
        "started_at": STARTED,
    }


def make_obs(run, message_id, claim_id, etype, name, attr, value, quote):
    fact = {
        "kind": "attribute",
        "entity_type": etype,
        "entity_name": name,
        "attribute": attr,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": run["source_id"],
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
        "claim_id": claim_id,
    }


def build(b_value="10000", b_quote="The Alder contract is 10,000.", with_b=True):
    ra = make_run("a.eml", "ha", 1)
    rb = make_run("b.eml", "hb", 1)
    rb2 = make_run("b.eml", "hb", 2)
    oa = make_obs(ra, "m1", "c0", "contract", "Alder", "value", "1000", "Alder is 1,000.")
    ob = make_obs(rb, "m2", "c1", "contract", "Alder", "value", b_value, b_quote)
    oc = make_obs(rb, "m2", "c2", "contract", "Alder", "deposit", "10000",
                  "The Alder contract is 10,000.")
    od = make_obs(rb, "m3", "c1", "contract", "Alder", "value", "10000",
                  "Still 10,000 as far as I know.")
    ob2 = make_obs(rb2, "m2", "c9", "project", "alder", "Value", b_value, b_quote)
    if with_b:
        observations = [oa, ob, oc, od, ob2]
    else:
        observations = [oa, oc, od]
    Ledger = _ledger_cls()
    ledger = Ledger(runs=[ra, rb, rb2], observations=observations, events=[])
    return ledger, {"oa": oa, "ob": ob, "oc": oc, "od": od, "ob2": ob2}


def make_c(entity_type=None):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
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
        "value": "1000",
    }


def _pop(d, key):
    if key in d:
        return d.pop(key)
    return _MISSING


def assert_corrected(got, orig, value, stated, cid):
    g = copy.deepcopy(got)
    gf = g["fact"]
    assert gf["value"] == value
    s = _pop(g, "stated_value")
    if s is _MISSING:
        s = _pop(gf, "stated_value")
    c = _pop(g, "correction_id")
    if c is _MISSING:
        c = _pop(gf, "correction_id")
    assert s == stated
    assert c == cid
    gf["value"] = orig["fact"]["value"]
    assert g == orig


def test_source_wrong_corrects_every_pass_reading():
    ledger, o = build()
    before = copy.deepcopy(ledger.observations)
    c = make_c()
    result = correction_ledger.apply(ledger, dict(CURRENT), [c])
    obs = list(field(result, "observations"))
    assert len(obs) == 5
    assert obs[0] == o["oa"]
    assert_corrected(obs[1], o["ob"], "1000", "10000", "x1")
    assert obs[2] == o["oc"]
    assert obs[3] == o["od"]
    assert_corrected(obs[4], o["ob2"], "1000", "10000", "x1")
    assert list(field(result, "statuses")) == [correction_ledger.status_row(c, "applied", None)]
    assert dict(field(result, "notes")) == {
        "attribute|contract|alder|value": "source corrected: x1",
        "attribute|project|alder|value": "source corrected: x1",
    }
    assert ledger.observations == before


def test_target_entity_type_limits_to_that_type():
    ledger, o = build()
    c = make_c(entity_type="contract")
    result = correction_ledger.apply(ledger, dict(CURRENT), [c])
    obs = list(field(result, "observations"))
    assert len(obs) == 5
    assert obs[0] == o["oa"]
    assert_corrected(obs[1], o["ob"], "1000", "10000", "x1")
    assert obs[2] == o["oc"]
    assert obs[3] == o["od"]
    assert obs[4] == o["ob2"]


def test_source_now_agrees():
    ledger, o = build(b_value="1000", b_quote="The Alder contract is 1,000.")
    c = make_c()
    result = correction_ledger.apply(ledger, dict(CURRENT), [c])
    obs = list(field(result, "observations"))
    assert obs[1] == o["ob"]
    assert obs[4] == o["ob2"]
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "source_now_agrees")
    ]


def test_source_now_states_other_value():
    ledger, o = build(b_value="12000")
    c = make_c()
    result = correction_ledger.apply(ledger, dict(CURRENT), [c])
    obs = list(field(result, "observations"))
    assert obs[1] == o["ob"]
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "source_now_states 12000")
    ]


def test_statement_gone():
    ledger, o = build(with_b=False)
    c = make_c()
    result = correction_ledger.apply(ledger, dict(CURRENT), [c])
    obs = list(field(result, "observations"))
    assert obs == [o["oa"], o["oc"], o["od"]]
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "statement_gone")
    ]


def test_withdrawn_correction_not_applied():
    ledger, o = build()
    c = make_c()
    w = copy.deepcopy(c)
    w["action"] = "withdrawn"
    w["at"] = "2026-12-27T10:00:00Z"
    w["note"] = "withdrawn"
    result = correction_ledger.apply(ledger, dict(CURRENT), [c, w])
    obs = list(field(result, "observations"))
    assert obs == [o["oa"], o["ob"], o["oc"], o["od"], o["ob2"]]
    statuses = list(field(result, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "correction_id") == "x1"
    assert field(statuses[0], "status") == "withdrawn"