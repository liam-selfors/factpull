# hotdocs-criterion: sha256:959436ae222ce7fc42e5aaed5ddad327ee4cc0df41b563022b1e6ef1b8e21157
"""AC-CID-001: score, similar and tokens compare observations as the
interface's "Matching" section states (covers R-CID-001)."""

import importlib.util
import sys
from pathlib import Path

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _local_normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _local_claim_key(fact):
    n = _local_normalize
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], n(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], n(fact["entity_name"]),
                 n(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], n(fact["entity_name"]),
                 n(fact["relation"]), fact["target_type"],
                 n(fact["target_name"])]
    return "|".join(parts)


def _find_fact_ledger_path():
    candidates = [Path.cwd() / "gen" / "fact-ledger"]
    here = Path(claim_identity.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            candidates.append(parent / "fact-ledger")
            break
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _claim_key_func():
    existing = sys.modules.get("fact_ledger")
    if existing is not None and hasattr(existing, "claim_key"):
        return existing.claim_key
    path = _find_fact_ledger_path()
    if path is not None:
        module = load_module(str(path), "fact_ledger")
        return module.claim_key
    return _local_claim_key


claim_key = _claim_key_func()

SOURCES = {"r1": "s", "r2": "s", "r3": "t"}


def evidence(start=None, end=None):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def entity_fact(name, start=None, end=None, entity_type="decision"):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(start, end),
    }


def attribute_fact(name, attribute, value, start=None, end=None):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(start, end),
    }


def relationship_fact(name, relation, target, start=None, end=None):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": target,
        "relation": relation,
        "evidence": evidence(start, end),
    }


_counter = [0]


def obs(fact, run_id):
    _counter[0] += 1
    return {
        "observation_id": "o" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
    }


def test_equal_claim_keys_score_99():
    x = obs(entity_fact("LCD screen"), "r1")
    y = obs(entity_fact("lcd  Screen"), "r2")
    assert claim_identity.score(x, y, SOURCES) == 99


def test_similar_entities_with_overlapping_spans_score_3():
    x = obs(entity_fact("jog-dial for volume", 0, 10), "r1")
    y = obs(entity_fact("jog-dial as volume control", 5, 20), "r2")
    assert claim_identity.score(x, y, SOURCES) == 3


def test_other_source_scores_0():
    x = obs(entity_fact("jog-dial for volume", 0, 10), "r1")
    y = obs(entity_fact("jog-dial as volume control", 5, 20), "r3")
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_different_slot_and_value_scores_0():
    x = obs(attribute_fact("LCD screen", "value", "very small"), "r1")
    y = obs(attribute_fact("LCD screen", "size", "basic"), "r2")
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_similar_name_same_slot_scores_2():
    x = obs(attribute_fact("LCD screen", "value", "very small"), "r1")
    y = obs(attribute_fact("the LCD screen", "Value", "basic, small"), "r2")
    assert x["claim_key"] != y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 2


def test_relationship_dissimilar_target_scores_0():
    x = obs(relationship_fact("remove LCD display", "supersedes",
                              "include small LCD screen"), "r1")
    y = obs(relationship_fact("remove LCD display", "supersedes",
                              "interface type"), "r2")
    assert claim_identity.score(x, y, SOURCES) == 0


def test_relationship_similar_target_scores_2():
    x = obs(relationship_fact("remove LCD display", "supersedes",
                              "include small LCD screen"), "r1")
    y = obs(relationship_fact("remove LCD display", "supersedes",
                              "include basic LCD screen"), "r2")
    assert x["claim_key"] != y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 2


def test_similar():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False


def test_tokens():
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}