# hotdocs-criterion: sha256:7e36fe161dc3ac6b9caa8c1462781f43e7bfa275ae67e84458c6886cef8b13d6
"""AC-CID-001: score, similar and tokens compare observations as the Matching section states."""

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
        parts = ["attribute", fact["entity_type"], n(fact["entity_name"]), n(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            n(fact["entity_name"]),
            n(fact["relation"]),
            fact["target_type"],
            n(fact["target_name"]),
        ]
    return "|".join(parts)


def _fact_ledger():
    here = Path(claim_identity.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


_FL = _fact_ledger()


def claim_key(fact):
    if _FL is not None:
        return _FL.claim_key(fact)
    return _local_claim_key(fact)


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}

_counter = [0]


def obs(run_id, kind, name, *, entity_type="decision", attribute=None, value=None,
        relation=None, target_type=None, target_name=None, start=None, end=None):
    fact = {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": None if value is None else "string",
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": "q",
            "confidence": 0.9,
        },
    }
    _counter[0] += 1
    return {
        "observation_id": "o" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
    }


def test_same_claim_key_scores_99():
    x = obs("r1", "entity", "LCD screen")
    y = obs("r2", "entity", "lcd  Screen")
    assert claim_identity.score(x, y, SOURCES) == 99


def test_entity_similar_names_overlapping_spans_score_3():
    x = obs("r1", "entity", "jog-dial for volume", start=0, end=10)
    y = obs("r2", "entity", "jog-dial as volume control", start=5, end=20)
    assert claim_identity.score(x, y, SOURCES) == 3


def test_entity_other_source_scores_0():
    x = obs("r1", "entity", "jog-dial for volume", start=0, end=10)
    y = obs("r3", "entity", "jog-dial as volume control", start=5, end=20)
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_needs_same_slot_or_value():
    x = obs("r1", "attribute", "LCD screen", attribute="value", value="very small")
    y = obs("r2", "attribute", "LCD screen", attribute="size", value="basic")
    assert claim_identity.score(x, y, SOURCES) == 0

    z = obs("r2", "attribute", "the LCD screen", attribute="Value", value="basic, small")
    assert x["claim_key"] != z["claim_key"]
    assert claim_identity.score(x, z, SOURCES) == 2


def test_relationship_needs_similar_target():
    x = obs("r1", "relationship", "remove LCD display", relation="supersedes",
            target_type="decision", target_name="include small LCD screen")
    y = obs("r2", "relationship", "remove LCD display", relation="supersedes",
            target_type="decision", target_name="interface type")
    assert claim_identity.score(x, y, SOURCES) == 0

    z = obs("r2", "relationship", "remove LCD display", relation="supersedes",
            target_type="decision", target_name="include basic LCD screen")
    assert claim_identity.score(x, z, SOURCES) == 2


def test_similar_and_tokens():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}