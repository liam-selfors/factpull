# hotdocs-criterion: sha256:aabaaa4fa108e87fdbb4730efb63ec11368c37c426c1ede99fc68a4db5ff87b0
import dataclasses
import importlib.util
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
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        gen = None
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _FallbackLedger
        base = gen / "fact-ledger"
        if (base / "fact_ledger.py").is_file():
            path = base / "fact_ledger.py"
        elif (base / "fact_ledger" / "__init__.py").is_file():
            path = base / "fact_ledger" / "__init__.py"
        else:
            return _FallbackLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except OSError:
                pass
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _FallbackLedger


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        return "|".join(["entity", fact["entity_type"], normalize(fact["entity_name"])])
    if kind == "attribute":
        return "|".join(["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                         normalize(fact["attribute"])])
    return "|".join(["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                     normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])])


ETYPE = "decision"
STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def run(rid, source, h):
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source,
        "content_hash": h,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + rid,
        "started_at": STARTED,
    }


RUNS = [
    run("r1", "s", "h1"),
    run("r2", "t", "h2"),
    run("r3", "u", "h3"),
    run("r4", "m", "h4"),
    run("r5", "d", "h5"),
]
SOURCE_OF = {r["run_id"]: r["source_id"] for r in RUNS}


def evidence(rid, start):
    return {
        "source_id": SOURCE_OF[rid],
        "location": {"start": start} if start is not None else None,
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(rid, name, attribute, value, start=None):
    return {
        "kind": "attribute",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(rid, start),
    }


def rel_fact(rid, name, relation, target, start=None):
    return {
        "kind": "relationship",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": ETYPE,
        "target_name": target,
        "relation": relation,
        "evidence": evidence(rid, start),
    }


def entity_fact(rid, name, start=None):
    return {
        "kind": "entity",
        "entity_type": ETYPE,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(rid, start),
    }


def entity_key(name):
    return claim_key({"kind": "entity", "entity_type": ETYPE, "entity_name": name})


def obs(oid, rid, fact, key=None):
    return {
        "observation_id": oid,
        "run_id": rid,
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def observations(with_o6=True, with_entities=False):
    out = [
        obs("o1", "r1", attr_fact("r1", "Budget", "amount", "$4MM", 100)),
        obs("o2", "r1", attr_fact("r1", "Budget", "amount", "$5MM", 900)),
        obs("o3", "r2", attr_fact("r2", "Raptor approval", "date", "2000-05")),
        obs("o4", "r3", attr_fact("r3", "Raptor approval", "date", "May 2000")),
    ]
    if with_entities:
        out.append(obs("o9", "r4", entity_fact("r4", "Advanced chip")))
    out.append(obs("o5", "r4", attr_fact("r4", "Advanced chip", "chip", "advanced chip", 50), key="K"))
    if with_o6:
        out.append(obs("o6", "r4", rel_fact("r4", "Regular chip", "supersedes", "Advanced chip", 400)))
    if with_entities:
        out.append(obs("o8", "r5", entity_fact("r5", "Chip")))
    out.append(obs("o7", "r5", attr_fact("r5", "Chip", "chip", "regular chip"), key="K"))
    return out


def make_ledger(obs_list):
    cls = _ledger_class()
    return cls(runs=[dict(r) for r in RUNS], observations=obs_list, events=[])


def claim_by(detection, kind, name):
    found = [c for c in field(detection, "claims")
             if field(c, "kind") == kind and field(c, "entity_name") == name]
    assert len(found) == 1, found
    return found[0]


def claim_by_key(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


def discs(detection, key, kind):
    return [d for d in field(detection, "discrepancies")
            if field(d, "claim_key") == key and field(d, "kind") == kind]


def test_ac_disc2_012_retired_entities_and_standing_values(tmp_path):
    ledger = make_ledger(observations())
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=str(tmp_path))

    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "value_conflict"]

    budget = claim_by(det, "attribute", "Budget")
    assert field(budget, "current_value") == "$5mm"
    bkey = field(budget, "claim_key")
    sup = discs(det, bkey, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds.")

    raptor = claim_by(det, "attribute", "Raptor approval")
    assert field(raptor, "current_value") == "2000-05"
    rkey = field(raptor, "claim_key")
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == rkey]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = claim_by_key(det, "K")
    assert field(k, "current_value") == "regular chip"
    ksup = discs(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds.")

    rel = claim_by(det, "relationship", "Regular chip")
    relsup = discs(det, field(rel, "claim_key"), "superseded")
    assert len(relsup) == 1
    assert field(relsup[0], "status") == "accepted"


def test_ac_disc2_012_without_supersedes_is_value_conflict(tmp_path):
    ledger = make_ledger(observations(with_o6=False))
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=str(tmp_path))

    vc = discs(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(claim_by_key(det, "K"), "current_value") == "advanced chip"


def test_ac_disc2_012_contradictions_with_retired_side_are_dropped(tmp_path):
    ledger = make_ledger(observations(with_o6=True, with_entities=True))
    contradictions = [
        ["K", entity_key("Chip")],
        [entity_key("Advanced chip"), entity_key("Chip")],
    ]
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, contradictions=contradictions,
                                      repo_root=str(tmp_path))
    keys = [field(c, "claim_key") for c in field(det, "claims")]
    assert "K" in keys
    assert entity_key("Chip") in keys
    assert entity_key("Advanced chip") in keys
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]