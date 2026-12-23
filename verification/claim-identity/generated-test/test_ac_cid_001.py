# hotdocs-criterion: sha256:cd3589ca3ea4df9ce51e33ea92fbacbe8d3725c035725e39ff3bc302e3e4076e
import re

import claim_identity


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}


def _normalize(text):
    # fact-ledger's documented normalize: None gives "", else casefold,
    # each run of whitespace replaced by one space, stripped.
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    # fact-ledger's documented claim_key, computed from its interface text.
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join("" if p is None else str(p) for p in parts)


def make_fact(kind, entity_name, entity_type="decision", attribute=None, value=None,
              value_type=None, target_type=None, target_name=None, relation=None,
              start=None, end=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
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


def obs(observation_id, run_id, fact):
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
    }


def test_entity_same_key_scores_99():
    x = obs("o1", "r1", make_fact("entity", "LCD screen"))
    y = obs("o2", "r2", make_fact("entity", "lcd  Screen"))
    assert x["claim_key"] == y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 99


def test_entity_similar_overlapping_scores_3_and_other_source_0():
    x = obs("o1", "r1", make_fact("entity", "jog-dial for volume", start=0, end=10))
    y = obs("o2", "r2", make_fact("entity", "jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, y, SOURCES) == 3
    z = obs("o3", "r3", make_fact("entity", "jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, z, SOURCES) == 0


def test_attribute_condition():
    x = obs("o1", "r1", make_fact("attribute", "LCD screen", attribute="value",
                                  value="very small", value_type="string"))
    y = obs("o2", "r2", make_fact("attribute", "LCD screen", attribute="size",
                                  value="basic", value_type="string"))
    assert claim_identity.score(x, y, SOURCES) == 0
    y2 = obs("o3", "r2", make_fact("attribute", "the LCD screen", attribute="Value",
                                   value="basic, small", value_type="string"))
    assert x["claim_key"] != y2["claim_key"]
    assert claim_identity.score(x, y2, SOURCES) == 2


def test_relationship_target_condition():
    x = obs("o1", "r1", make_fact("relationship", "remove LCD display", relation="supersedes",
                                  target_type="decision", target_name="include small LCD screen"))
    y = obs("o2", "r2", make_fact("relationship", "remove LCD display", relation="supersedes",
                                  target_type="decision", target_name="interface type"))
    assert claim_identity.score(x, y, SOURCES) == 0
    y2 = obs("o3", "r2", make_fact("relationship", "remove LCD display", relation="supersedes",
                                   target_type="decision", target_name="include basic LCD screen"))
    assert claim_identity.score(x, y2, SOURCES) == 2


def test_similar_and_tokens():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}