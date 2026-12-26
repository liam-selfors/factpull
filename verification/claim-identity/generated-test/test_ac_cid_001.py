# hotdocs-criterion: sha256:58f706e0ae8321b93363bad75411d7c0c31a81619113162857d167a5544b6018
import re

import claim_identity


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}

_counter = [0]


def _normalize(text):
    # fact-ledger normalize, as its interface documents it
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def _claim_key(fact):
    # fact-ledger claim_key, as its interface documents it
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


def obs(run_id, fact):
    _counter[0] += 1
    return {
        "observation_id": "obs" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
    }


def entity(name, run_id, start=None, end=None):
    return obs(run_id, make_fact("entity", "decision", name, start=start, end=end))


def attribute(name, attr, value, run_id):
    return obs(run_id, make_fact("attribute", "decision", name, attribute=attr,
                                 value=value, value_type="string"))


def relationship(name, target, run_id):
    return obs(run_id, make_fact("relationship", "decision", name,
                                 target_type="decision", target_name=target,
                                 relation="supersedes"))


def test_score_equal_keys_is_99():
    x = entity("LCD screen", "r1")
    y = entity("lcd  Screen", "r2")
    assert claim_identity.score(x, y, SOURCES) == 99


def test_score_similar_entities_with_overlapping_spans_is_3():
    x = entity("jog-dial for volume", "r1", 0, 10)
    y = entity("jog-dial as volume control", "r2", 5, 20)
    assert claim_identity.score(x, y, SOURCES) == 3


def test_score_other_source_is_0():
    x = entity("jog-dial for volume", "r1", 0, 10)
    y = entity("jog-dial as volume control", "r3", 5, 20)
    assert claim_identity.score(x, y, SOURCES) == 0


def test_score_attributes():
    x = attribute("LCD screen", "value", "very small", "r1")
    y = attribute("LCD screen", "size", "basic", "r2")
    assert claim_identity.score(x, y, SOURCES) == 0
    z = attribute("the LCD screen", "Value", "basic, small", "r2")
    assert claim_identity.score(x, z, SOURCES) == 2


def test_score_relationships():
    x = relationship("remove LCD display", "include small LCD screen", "r1")
    y = relationship("remove LCD display", "interface type", "r2")
    assert claim_identity.score(x, y, SOURCES) == 0
    z = relationship("remove LCD display", "include basic LCD screen", "r2")
    assert claim_identity.score(x, z, SOURCES) == 2


def test_similar_and_tokens():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}