# hotdocs-criterion: sha256:9e98c6a0bb46b6f122a21fe7789e157757dbdb325abaccd5e1059bc700730ea1
"""AC-CID-001: score, similar and tokens compare observations per the Matching section."""

import re

import claim_identity


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}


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


def _evidence(start=None, end=None):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def _fact(kind, name, *, entity_type="decision", attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None,
          start=None, end=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(start, end),
    }


_counter = [0]


def _obs(run_id, fact):
    _counter[0] += 1
    return {
        "observation_id": "obs" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": _claim_key(fact),
        "fact": fact,
    }


def _entity(name, run_id, start=None, end=None):
    return _obs(run_id, _fact("entity", name, start=start, end=end))


def _attribute(name, attribute, value, run_id):
    return _obs(
        run_id,
        _fact("attribute", name, attribute=attribute, value=value, value_type="string"),
    )


def _relationship(name, relation, target, run_id):
    return _obs(
        run_id,
        _fact(
            "relationship",
            name,
            relation=relation,
            target_type="decision",
            target_name=target,
        ),
    )


def test_entity_same_claim_key_scores_99():
    x = _entity("LCD screen", "r1")
    y = _entity("lcd  Screen", "r2")
    assert x["claim_key"] == y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 99


def test_entity_similar_names_with_overlapping_spans_scores_3():
    x = _entity("jog-dial for volume", "r1", start=0, end=10)
    y = _entity("jog-dial as volume control", "r2", start=5, end=20)
    assert claim_identity.score(x, y, SOURCES) == 3


def test_entity_in_another_source_scores_0():
    x = _entity("jog-dial for volume", "r1", start=0, end=10)
    y = _entity("jog-dial as volume control", "r3", start=5, end=20)
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_different_slot_and_value_scores_0():
    x = _attribute("LCD screen", "value", "very small", "r1")
    y = _attribute("LCD screen", "size", "basic", "r2")
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_similar_name_same_slot_scores_2():
    x = _attribute("LCD screen", "value", "very small", "r1")
    y = _attribute("the LCD screen", "Value", "basic, small", "r2")
    assert x["claim_key"] != y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 2


def test_relationship_dissimilar_target_scores_0():
    x = _relationship("remove LCD display", "supersedes", "include small LCD screen", "r1")
    y = _relationship("remove LCD display", "supersedes", "interface type", "r2")
    assert claim_identity.score(x, y, SOURCES) == 0


def test_relationship_similar_target_scores_2():
    x = _relationship("remove LCD display", "supersedes", "include small LCD screen", "r1")
    y = _relationship("remove LCD display", "supersedes", "include basic LCD screen", "r2")
    assert x["claim_key"] != y["claim_key"]
    assert claim_identity.score(x, y, SOURCES) == 2


def test_similar():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False


def test_tokens():
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}