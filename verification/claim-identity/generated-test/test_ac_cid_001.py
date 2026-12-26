# hotdocs-criterion: sha256:2c9fecf37d813723abaafe26297d699e689c1bc786c6dd0824cdca7fa8556343
import re

import claim_identity


def _normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    """fact-ledger claim_key(fact), exactly as its interface documents it."""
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
    return "|".join(parts)


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}


def evidence(start=None, end=None):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def make_fact(kind, entity_type, entity_name, attribute=None, value=None,
              value_type=None, target_type=None, target_name=None,
              relation=None, start=None, end=None):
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
        "evidence": evidence(start, end),
    }


_counter = [0]


def obs(run_id, fact):
    _counter[0] += 1
    return {
        "observation_id": "o" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
    }


def entity(name, start=None, end=None):
    return make_fact("entity", "decision", name, start=start, end=end)


def attribute(name, attr, value):
    return make_fact("attribute", "decision", name, attribute=attr, value=value,
                     value_type="string")


def relationship(name, target):
    return make_fact("relationship", "decision", name, target_type="decision",
                     target_name=target, relation="supersedes")


def test_entity_same_key_scores_99():
    x = obs("r1", entity("LCD screen"))
    y = obs("r2", entity("lcd  Screen"))
    assert claim_identity.score(x, y, SOURCES) == 99


def test_entity_similar_overlapping_scores_3():
    x = obs("r1", entity("jog-dial for volume", start=0, end=10))
    y = obs("r2", entity("jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, y, SOURCES) == 3


def test_entity_other_source_scores_0():
    x = obs("r1", entity("jog-dial for volume", start=0, end=10))
    y = obs("r3", entity("jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_different_slot_and_value_scores_0():
    x = obs("r1", attribute("LCD screen", "value", "very small"))
    y = obs("r2", attribute("LCD screen", "size", "basic"))
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_same_slot_similar_name_scores_2():
    x = obs("r1", attribute("LCD screen", "value", "very small"))
    y = obs("r2", attribute("the LCD screen", "Value", "basic, small"))
    assert x["claim_key"] != y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 2


def test_relationship_dissimilar_target_scores_0():
    x = obs("r1", relationship("remove LCD display", "include small LCD screen"))
    y = obs("r2", relationship("remove LCD display", "interface type"))
    assert claim_identity.score(x, y, SOURCES) == 0


def test_relationship_similar_target_scores_2():
    x = obs("r1", relationship("remove LCD display", "include small LCD screen"))
    y = obs("r2", relationship("remove LCD display", "include basic LCD screen"))
    assert claim_identity.score(x, y, SOURCES) == 2


def test_similar_and_tokens():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}