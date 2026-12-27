# hotdocs-criterion: sha256:8253911a93cbc6eba62659b73b4be24bf2265553409a8e4126b10380da61fa62
"""AC-CORR-008: two corrections of one statement, spelled two ways (R-CORR-002)."""

import copy
import dataclasses
import importlib.util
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


def _gen_dir():
    try:
        here = Path(correction_ledger.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _repo_root_kwargs():
    gen = _gen_dir()
    if gen is None:
        return {}
    return {"repo_root": str(gen.parent)}


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _LocalLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _LocalLedger)
        except OSError:
            pass
    try:
        module = load_module(str(path), "fact_ledger")
    except Exception:
        return _LocalLedger
    return getattr(module, "Ledger", _LocalLedger)


CLAIM_KEY = "attribute|contract|alder|value"
QUOTE = "The Alder contract is 10,000."

RUN_B = {
    "run_id": "rb",
    "kind": "extraction",
    "source_id": "b.eml",
    "content_hash": "hb",
    "model": "m",
    "prompt_version": "p",
    "pass_no": 1,
    "output_digest": "db",
    "started_at": "2026-12-20T10:00:00Z",
}

OB = {
    "observation_id": "ob",
    "run_id": "rb",
    "claim_key": CLAIM_KEY,
    "claim_id": "claim-alder-value",
    "message_id": "m2",
    "fact": {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": "10,000",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.eml",
            "location": None,
            "quote": QUOTE,
            "confidence": 0.9,
        },
    },
}

CURRENT = {"b.eml": "hb"}


def record_c():
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "invoice",
        "verb": "source_wrong",
        "value": "1,000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": QUOTE,
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def record_d(value="1200", entity_type="Contract"):
    return {
        "correction_id": "x2",
        "at": "2026-12-27T10:00:00Z",
        "action": "corrected",
        "actor": "person:bo",
        "note": "amendment",
        "verb": "source_wrong",
        "value": value,
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder contract is 10,000",
            "stated_value": "10000",
            "entity_name": "ALDER",
            "attribute": "value",
            "entity_type": entity_type,
        },
    }


def make_ledger(observations):
    cls = _ledger_class()
    return cls(
        runs=[copy.deepcopy(RUN_B)],
        observations=copy.deepcopy(observations),
        events=[],
    )


def statuses_by_id(applied):
    rows = list(field(applied, "statuses"))
    return [(field(r, "correction_id"), field(r, "status")) for r in rows]


def test_disputed_when_values_differ_same_statement_spelled_two_ways():
    ledger = make_ledger([OB])
    applied = correction_ledger.apply(
        ledger, dict(CURRENT), [record_c(), record_d()], **_repo_root_kwargs()
    )

    observations = list(field(applied, "observations"))
    assert len(observations) == 1
    assert observations[0] == OB

    assert statuses_by_id(applied) == [("x1", "disputed"), ("x2", "disputed")]

    assert list(field(applied, "disputes")) == [
        {
            "claim_key": CLAIM_KEY,
            "source_id": "b.eml",
            "corrections": [
                {
                    "correction_id": "x1",
                    "actor": "person:ann",
                    "at": "2026-12-26T10:00:00Z",
                    "note": "invoice",
                    "value": "1,000",
                },
                {
                    "correction_id": "x2",
                    "actor": "person:bo",
                    "at": "2026-12-27T10:00:00Z",
                    "note": "amendment",
                    "value": "1200",
                },
            ],
        }
    ]


def test_applied_when_values_agree_as_values():
    ledger = make_ledger([OB])
    applied = correction_ledger.apply(
        ledger, dict(CURRENT), [record_c(), record_d(value="1000")], **_repo_root_kwargs()
    )

    observations = list(field(applied, "observations"))
    assert len(observations) == 1
    ob = observations[0]
    assert field(field(ob, "fact"), "value") == "1,000"
    assert field(ob, "correction_id") == "x1"

    assert statuses_by_id(applied) == [("x1", "applied"), ("x2", "applied")]
    assert list(field(applied, "disputes")) == []


def test_disputed_without_observations_gives_no_dispute_entry():
    ledger = make_ledger([])
    applied = correction_ledger.apply(
        ledger, dict(CURRENT), [record_c(), record_d(entity_type=None)], **_repo_root_kwargs()
    )

    assert statuses_by_id(applied) == [("x1", "disputed"), ("x2", "disputed")]
    assert list(field(applied, "disputes")) == []