# hotdocs-criterion: sha256:ef59b914e0ccdfe928cd60e2972ca035b6ed8871a46d1579a607a02265e14c03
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
    try:
        path = _find_fact_ledger_path()
        if path is None:
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except OSError:
                pass
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def entity_fact(entity_type, entity_name, source_id):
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
        "evidence": evidence(source_id),
    }


def attribute_fact(entity_type, entity_name, attribute, value, source_id):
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
        "evidence": evidence(source_id),
    }


def relationship_fact(entity_type, entity_name, relation, target_type, target_name, source_id):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(source_id),
    }


def make_run(source_id, content_hash):
    digest = "digest-" + source_id
    return {
        "run_id": run_id(source_id, content_hash, "m", "p", 1, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": "2026-12-01T09:00:00Z",
    }


def make_obs(run, fact, key=None, entity_key=None):
    obs = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if entity_key is not None:
        obs["entity_key"] = entity_key
    return obs


def build():
    ra = make_run("a", "ha")
    rb = make_run("b", "hb")
    x1 = make_obs(ra, entity_fact("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = make_obs(rb, attribute_fact("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = make_obs(rb, relationship_fact("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"))
    x5 = make_obs(ra, attribute_fact("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = make_obs(
        rb,
        attribute_fact("decision", "Original value", "value", "$4 MM", "b"),
        key="attribute|risk|cmp|amount",
        entity_key="entity|decision|original value",
    )
    x6 = make_obs(rb, entity_fact("decision", "Original value", "b"))
    Ledger = _ledger_class()
    ledger = Ledger(runs=[ra, rb], observations=[x1, x2, x3, x5, x4, x6], events=[])
    return ledger, {"x1": x1, "x2": x2, "x3": x3, "x4": x4, "x5": x5, "x6": x6}


def run_detect(ledger, contradictions):
    return discrepancy_detector.detect(
        ledger,
        {"a": "ha", "b": "hb"},
        now="2026-12-10T10:00:00Z",
        contradictions=contradictions,
    )


def kinds_and_keys(detection):
    return [(field(d, "kind"), field(d, "claim_key")) for d in field(detection, "discrepancies")]


def test_contradiction_filtering_and_fields():
    ledger, obs = build()
    detection = run_detect(ledger, [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]])
    assert kinds_and_keys(detection) == [("value_conflict", D), ("contradiction", A)]

    contradiction = field(detection, "discrepancies")[1]
    assert field(contradiction, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(contradiction, "status") == "open"
    assert list(field(contradiction, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(contradiction, "observation_ids")) == [
        obs["x1"]["observation_id"],
        obs["x2"]["observation_id"],
    ]
    assert list(field(contradiction, "source_ids")) == ["a", "b"]
    assert field(contradiction, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_relationship_pair_alone_uses_relationship_label():
    ledger, _ = build()
    detection = run_detect(ledger, [[C, A]])
    found = [d for d in field(detection, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(found) == 1
    assert list(field(found[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_no_contradictions_gives_only_value_conflict():
    ledger, _ = build()
    detection = run_detect(ledger, [])
    assert kinds_and_keys(detection) == [("value_conflict", D)]