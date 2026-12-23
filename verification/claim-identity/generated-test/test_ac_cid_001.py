# hotdocs-criterion: sha256:4c2cdacfa550432ac609fb51eafbe7989b2ccec2af6f98baf2504164b3c1a947
"""AC-CID-001: score, similar and tokens compare observations as the
interface's "Matching" section states (covers R-CID-001)."""

import claim_identity


SOURCES = {"r1": "s", "r2": "s", "r3": "t"}


def _normalize(text):
    # fact-ledger normalize, as its interface documents it
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    # fact-ledger claim_key(fact), as its interface documents it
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


def fact(
    kind,
    name,
    *,
    entity_type="decision",
    attribute=None,
    value=None,
    value_type=None,
    target_type=None,
    target_name=None,
    relation=None,
    start=None,
    end=None,
):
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
        "evidence": evidence(start, end),
    }


_counter = [0]


def obs(run_id, f):
    _counter[0] += 1
    return {
        "observation_id": "obs" + str(_counter[0]),
        "run_id": run_id,
        "claim_key": claim_key(f),
        "fact": f,
    }


def test_same_key_entities_score_99():
    x = obs("r1", fact("entity", "LCD screen"))
    y = obs("r2", fact("entity", "lcd  Screen"))
    assert claim_identity.score(x, y, SOURCES) == 99


def test_similar_entities_with_overlapping_spans_score_3():
    x = obs("r1", fact("entity", "jog-dial for volume", start=0, end=10))
    y = obs("r2", fact("entity", "jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, y, SOURCES) == 3


def test_other_source_scores_0():
    x = obs("r1", fact("entity", "jog-dial for volume", start=0, end=10))
    y = obs("r3", fact("entity", "jog-dial as volume control", start=5, end=20))
    assert claim_identity.score(x, y, SOURCES) == 0


def test_attribute_slot_or_value_condition():
    x = obs(
        "r1",
        fact("attribute", "LCD screen", attribute="value", value="very small", value_type="string"),
    )
    y_diff = obs(
        "r2",
        fact("attribute", "LCD screen", attribute="size", value="basic", value_type="string"),
    )
    assert claim_identity.score(x, y_diff, SOURCES) == 0

    y_same_slot = obs(
        "r2",
        fact("attribute", "the LCD screen", attribute="Value", value="basic, small", value_type="string"),
    )
    assert x["claim_key"] != y_same_slot["claim_key"]
    assert claim_identity.score(x, y_same_slot, SOURCES) == 2


def test_relationship_target_condition():
    x = obs(
        "r1",
        fact(
            "relationship",
            "remove LCD display",
            relation="supersedes",
            target_type="decision",
            target_name="include small LCD screen",
        ),
    )
    y_other = obs(
        "r2",
        fact(
            "relationship",
            "remove LCD display",
            relation="supersedes",
            target_type="decision",
            target_name="interface type",
        ),
    )
    assert claim_identity.score(x, y_other, SOURCES) == 0

    y_similar = obs(
        "r2",
        fact(
            "relationship",
            "remove LCD display",
            relation="supersedes",
            target_type="decision",
            target_name="include basic LCD screen",
        ),
    )
    assert claim_identity.score(x, y_similar, SOURCES) == 2


def test_similar_and_tokens():
    assert claim_identity.similar("the volume dial", "volume dial") is True
    assert claim_identity.similar("use tmux", "use nohup or tmux") is True
    assert claim_identity.similar("", "") is True
    assert claim_identity.similar("a b", "c d") is False
    assert claim_identity.tokens("The Jog-Dial, for 2") == {"jog", "dial", "2"}