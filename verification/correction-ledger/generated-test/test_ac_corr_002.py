# hotdocs-criterion: sha256:88cf0f8ea263ce5961b9a2e66eba4a7c256ba905f89cfbeb1c4520cf974712b7
"""AC-CORR-002: apply applies corrections in force to a build's observations
and gives each correction its status and reason."""

import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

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
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    cand = Path(os.getcwd()) / "gen"
    if cand.is_dir():
        return cand
    return None


_CACHE = {}


def _repo_root():
    gen = _find_gen()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return str(gen.parent)
    return os.getcwd()


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    if "Ledger" in _CACHE:
        return _CACHE["Ledger"]
    cls = None
    candidates = []
    rr = Path(_repo_root())
    candidates.append(rr / "gen" / "fact-ledger")
    gen = _find_gen()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            continue
        try:
            existing = sys.modules.get("fact_ledger")
            mod = None
            if existing is not None and getattr(existing, "__file__", None):
                if Path(existing.__file__).resolve() == path.resolve():
                    mod = existing
            if mod is None:
                mod = load_module(str(path), "fact_ledger")
            cls = mod.Ledger
            break
        except Exception:
            cls = None
    if cls is None:
        cls = _FallbackLedger
    _CACHE["Ledger"] = cls
    return cls


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def attr_key(attribute):
    return "|".join(["attribute", "contract", _norm("Alder"), _norm(attribute)])


KEY_VALUE = "attribute|contract|alder|value"


def attr_fact(attribute, value, quote, source_id):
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
            "source_id": source_id,
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }


def obs(obs_id, run_id, source_id, message_id, claim_id, attribute, value, quote):
    fact = attr_fact(attribute, value, quote, source_id)
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": attr_key(attribute),
        "fact": fact,
        "message_id": message_id,
        "claim_id": claim_id,
    }


def run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


RUNS = [run("ra", "a.eml", "ha"), run("rb", "b.eml", "hb")]
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def make_oa():
    return obs("oa", "ra", "a.eml", "m1", "c0", "value", "1000", "Alder is 1,000.")


def make_ob(value="10000"):
    return obs("ob", "rb", "b.eml", "m2", "c1", "value", value, "The Alder contract is 10,000.")


def make_oc():
    return obs("oc", "rb", "b.eml", "m2", "c2", "deposit", "10000", "The Alder contract is 10,000.")


def make_od():
    return obs("od", "rb", "b.eml", "m3", "c1", "value", "10000", "Still 10,000 as far as I know.")


def make_ledger(observations):
    cls = _ledger_class()
    return cls(runs=copy.deepcopy(RUNS), observations=copy.deepcopy(observations), events=[])


def target_c():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "claim_id": "c1",
        "message_id": "m2",
        "stated_value": "10000",
        "quote": "The Alder contract is 10,000.",
    }


def record_c(verb="source_wrong", value="1000"):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": verb,
        "target": target_c(),
        "value": value,
    }


def do_apply(observations, records):
    return correction_ledger.apply(
        make_ledger(observations), dict(CURRENT), copy.deepcopy(records), repo_root=_repo_root()
    )


def test_claim_key_is_expected():
    assert make_ob()["claim_key"] == KEY_VALUE


def test_source_wrong_applies_only_to_named_statement():
    applied = do_apply([make_oa(), make_ob(), make_oc(), make_od()], [record_c()])

    expected_ob = make_ob()
    expected_ob["fact"]["value"] = "1000"
    expected_ob["stated_value"] = "10000"
    expected_ob["correction_id"] = "x1"

    assert list(field(applied, "observations")) == [make_oa(), expected_ob, make_oc(), make_od()]
    assert list(field(applied, "statuses")) == [correction_ledger.status_row(record_c(), "applied", None)]
    assert dict(field(applied, "notes")) == {KEY_VALUE: "source corrected: x1"}


@pytest.mark.parametrize(
    "ob_value, reason",
    [("1000", "source_now_agrees"), ("12000", "source_now_states 12000")],
)
def test_not_applied_when_source_changed(ob_value, reason):
    observations = [make_oa(), make_ob(ob_value), make_oc(), make_od()]
    applied = do_apply(observations, [record_c()])
    assert list(field(applied, "observations")) == [make_oa(), make_ob(ob_value), make_oc(), make_od()]
    assert list(field(applied, "statuses")) == [correction_ledger.status_row(record_c(), "not_applied", reason)]


def test_not_applied_statement_gone():
    applied = do_apply([make_oa(), make_oc(), make_od()], [record_c()])
    assert list(field(applied, "observations")) == [make_oa(), make_oc(), make_od()]
    assert list(field(applied, "statuses")) == [
        correction_ledger.status_row(record_c(), "not_applied", "statement_gone")
    ]


def test_withdrawn():
    c = record_c()
    w = record_c()
    w["action"] = "withdrawn"
    w["at"] = "2026-12-26T12:00:00Z"
    w["note"] = "mistake"
    applied = do_apply([make_oa(), make_ob(), make_oc(), make_od()], [c, w])
    assert list(field(applied, "observations")) == [make_oa(), make_ob(), make_oc(), make_od()]
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "correction_id") == "x1"
    assert field(statuses[0], "status") == "withdrawn"


def test_disputed():
    o0 = obs("o0", "ra", "a.eml", "m0", "c1", "price", "900", "Alder price 900.")
    t = target_c()
    reordered = {}
    for k in reversed(list(t.keys())):
        reordered[k] = t[k]
    assert list(reordered.keys()) != list(t.keys())
    d = {
        "correction_id": "x2",
        "at": "2026-12-27T09:00:00Z",
        "action": "corrected",
        "actor": "person:bo",
        "note": "per quote",
        "verb": "source_wrong",
        "target": reordered,
        "value": "1200",
    }
    applied = do_apply([o0, make_oa(), make_ob(), make_oc(), make_od()], [record_c(), d])

    assert list(field(applied, "observations")) == [
        obs("o0", "ra", "a.eml", "m0", "c1", "price", "900", "Alder price 900."),
        make_oa(), make_ob(), make_oc(), make_od(),
    ]
    statuses = list(field(applied, "statuses"))
    assert [field(s, "correction_id") for s in statuses] == ["x1", "x2"]
    assert [field(s, "status") for s in statuses] == ["disputed", "disputed"]
    assert list(field(applied, "disputes")) == [
        {
            "claim_key": KEY_VALUE,
            "source_id": "b.eml",
            "corrections": [
                {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z",
                 "note": "per invoice", "value": "1000"},
                {"correction_id": "x2", "actor": "person:bo", "at": "2026-12-27T09:00:00Z",
                 "note": "per quote", "value": "1200"},
            ],
        }
    ]


def test_not_a_fact_leaves_out_the_statement():
    c = record_c(verb="not_a_fact", value=None)
    applied = do_apply([make_oa(), make_ob()], [c])
    observations = list(field(applied, "observations"))
    assert observations == [make_oa()]
    assert dict(field(applied, "notes")) == {KEY_VALUE: "not a fact: x1"}
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "status") == "applied"


def test_missing_adds_run_and_observation():
    m = {
        "correction_id": "x3",
        "at": "2026-12-26T11:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "said on the call",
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
    applied = do_apply([make_oa(), make_ob(), make_oc(), make_od()], [m])

    runs = list(field(applied, "runs"))
    last_run = runs[-1]
    assert field(last_run, "run_id") == "correction:x3"
    assert field(last_run, "kind") == "correction"
    assert field(last_run, "source_id") == "a.eml"
    assert field(last_run, "content_hash") == "ha"

    observations = list(field(applied, "observations"))
    last = observations[-1]
    assert field(last, "observation_id") == "correction:x3"
    assert field(last, "claim_key") == "attribute|contract|alder|phase_two_value"
    assert field(field(last, "fact"), "value") == "1500"
    assert field(last, "entered_by") == "person:liam"

    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "correction_id") == "x3"
    assert field(statuses[0], "status") == "applied"