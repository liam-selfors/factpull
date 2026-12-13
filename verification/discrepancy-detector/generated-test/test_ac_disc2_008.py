# hotdocs-criterion: sha256:87d27d81c8e90293bdc237dc93e307fb6af9f532fc923822e4b3958dbba7601c
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    candidates = []
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    path = _find_fact_ledger_path()
    if path is None:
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
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _entity(entity_type, entity_name, quote="q", confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def _attribute(entity_type, entity_name, attribute, value, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": "s", "location": None, "quote": quote, "confidence": confidence},
    }


def test_ac_disc2_008_dropped_claims_and_tie_break():
    Ledger = _ledger_class()

    def make_run(name, content_hash, pass_no, started_at):
        digest = "digest-" + name
        rid = _run_id("s", content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started_at,
        }

    runs = {
        "p0": make_run("p0", "h00", 1, "2026-12-09T08:00:00Z"),
        "p1": make_run("p1", "h0", 1, "2026-12-09T09:00:00Z"),
        "p2": make_run("p2", "h0", 2, "2026-12-09T09:00:01Z"),
        "c1": make_run("c1", "h1", 1, "2026-12-09T10:00:00Z"),
        "c2": make_run("c2", "h1", 2, "2026-12-09T10:00:01Z"),
    }
    run_order = ["p0", "p1", "p2", "c1", "c2"]

    specs = [
        ("k0", "p0", _entity("risk", "Ancient")),
        ("k1", "p1", _entity("risk", "Over budget", quote="point three")),
        ("k2", "p2", _entity("risk", "Over budget", quote="point three")),
        ("k3", "p1", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k4", "p2", _attribute("risk", "Over budget", "amount", "0.3")),
        ("k5", "p1", _entity("decision", "Half seen")),
        ("k6", "p1", _entity("decision", "Kept")),
        ("k7", "p2", _entity("decision", "Kept")),
        ("k8", "c1", _entity("decision", "Kept")),
        ("k9", "c2", _entity("decision", "Kept")),
        ("k10", "c1", _attribute("decision", "Case", "material", "rubber")),
        ("k11", "c2", _attribute("decision", "Case", "material", "plastic")),
    ]
    observations = []
    ids = {}
    for name, run_name, fact in specs:
        rid = runs[run_name]["run_id"]
        oid = _observation_id(rid, fact)
        ids[name] = oid
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": _claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    assert len(set(ids.values())) == len(ids)

    ledger = Ledger(runs=[runs[n] for n in run_order], observations=observations, events=[])

    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")

    claims = list(field(detection, "claims"))
    assert [field(c, "claim_key") for c in claims] == [
        "entity|decision|kept",
        "attribute|decision|case|material",
        "entity|risk|over budget",
        "attribute|risk|over budget|amount",
    ]

    third = claims[2]
    expected_third = {
        "claim_key": "entity|risk|over budget",
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": "Over budget",
        "subject": None,
        "target_name": None,
        "current_value": "true",
        "support": 0,
        "runs": 2,
        "first_seen": "2026-12-09T09:00:00Z",
        "last_seen": "2026-12-09T09:00:01Z",
    }
    for name, expected in expected_third.items():
        assert field(third, name) == expected, name
    assert third == discrepancy_detector.Claim(**expected_third)

    fourth = claims[3]
    assert field(fourth, "current_value") == "0.3"
    assert field(fourth, "support") == 0

    case_claim = claims[1]
    assert field(case_claim, "entity_name") == "Case"
    assert field(case_claim, "current_value") == "plastic"

    discrepancies = list(field(detection, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discrepancies] == [
        ("value_conflict", "attribute|decision|case|material"),
        ("dropped", "entity|risk|over budget"),
    ]

    dropped = discrepancies[1]
    assert list(field(dropped, "values")) == ["true"]
    assert list(field(dropped, "observation_ids")) == [ids["k1"], ids["k2"]]
    assert list(field(dropped, "source_ids")) == ["s"]
    assert field(dropped, "status") == "open"
    assert field(dropped, "suggested_check") == (
        'Seen in every pass of the previous version of s but in none of the current one. '
        'Check whether "point three" was removed or missed.'
    )