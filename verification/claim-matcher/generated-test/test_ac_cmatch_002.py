# hotdocs-criterion: sha256:e314fda1df7a8dca8186e2422925496ff31f317ac17699b71d4b202b6ebfa2bc
"""AC-CMATCH-002: canonicalize calls the model and applies its groups as Step 2 states."""

import dataclasses

import claim_matcher


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        return "|".join(["entity", fact["entity_type"], normalize(fact["entity_name"])])
    if kind == "attribute":
        return "|".join(
            ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
        )
    return "|".join(
        [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    )


class Stub:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.reply


def make_run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "mx",
        "prompt_version": "1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def evidence(source_id, quote):
    return {
        "source_id": source_id,
        "location": {"start": 0, "end": 5},
        "quote": quote,
        "confidence": 0.9,
    }


def attr_fact(source_id, etype, name, attribute, value, quote):
    return {
        "kind": "attribute",
        "entity_type": etype,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id, quote),
    }


def entity_fact(source_id, etype, name, quote):
    return {
        "kind": "entity",
        "entity_type": etype,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id, quote),
    }


def make_obs(obs_id, run_id, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def runs():
    return [make_run("rm", "m", "hm"), make_run("re", "e", "he"), make_run("rx", "m", "hx")]


def g1():
    return make_obs("g1", "rm", attr_fact("m", "risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value"))


def g2():
    return make_obs("g2", "re", attr_fact("e", "decision", "Original value", "value", "$4 MM", "is $4 MM, not $5 MM"))


def g3():
    return make_obs("g3", "re", attr_fact("e", "decision", "Allocation", "owner", "Jeff Ader", "allocated to Jeff Ader"))


def g4():
    return make_obs("g4", "rx", attr_fact("m", "risk", "Old", "x", "1", "q"))


def g5():
    return make_obs("g5", "re", entity_fact("e", "decision", "Original value", "q"))


def g6():
    return make_obs("g6", "rm", attr_fact("m", "risk", "CMP deal misallocated", "amount", "$5 MM", "The $5 MM of orig value"))


def reply():
    return {
        "groups": [
            {"members": [2, 1, 1], "confidence": 0.9},
            {"members": [3, 1], "confidence": 0.95},
            {"members": [3, 9], "confidence": 0.9},
            {"members": [1, 3], "confidence": 0.5},
        ]
    }


EXPECTED_PROMPT = (
    "1. risk \"CMP deal misallocated\": amount = $5 MM | \"The $5 MM of orig value\" | m\n"
    "2. decision \"Original value\": value = $4 MM | \"is $4 MM, not $5 MM\" | e\n"
    "3. decision \"Allocation\": owner = Jeff Ader | \"allocated to Jeff Ader\" | e"
)


def full_ledger():
    return Ledger(runs=runs(), observations=[g1(), g2(), g3(), g4(), g5(), g6()], events=[])


def test_groups_applied_with_model():
    stub = Stub(reply())
    result = claim_matcher.canonicalize(
        full_ledger(), {"m": "hm", "e": "he"}, model="m1", call=stub, cache_dir="c"
    )

    assert len(stub.calls) == 1
    args, kwargs = stub.calls[0]
    assert args == (claim_matcher.ALIGN_PROMPT, EXPECTED_PROMPT, claim_matcher.ALIGN_SCHEMA)
    assert kwargs == {"model": "m1", "cache_dir": "c"}

    obs = list(field(result, "observations"))
    assert len(obs) == 6
    r1, r2, r3, r4, r5, r6 = obs

    assert field(r2, "claim_key") == "attribute|risk|cmp deal misallocated|amount"
    assert field(r2, "raw_claim_key") == "attribute|decision|original value|value"

    for o in (r1, r3, r4, r5, r6):
        assert field(o, "claim_key") == field(o, "raw_claim_key")


def test_no_call_when_model_none():
    stub = Stub(reply())
    result = claim_matcher.canonicalize(full_ledger(), {"m": "hm", "e": "he"}, model=None, call=stub)
    assert stub.calls == []
    r2 = list(field(result, "observations"))[1]
    assert field(r2, "claim_key") == "attribute|decision|original value|value"


def test_no_call_with_fewer_than_two_candidates():
    stub = Stub(reply())
    ledger = Ledger(runs=runs(), observations=[g1(), g4()], events=[])
    claim_matcher.canonicalize(ledger, {"m": "hm", "e": "he"}, model="m1", call=stub)
    assert stub.calls == []


def test_batches_of_300():
    run_list = [make_run("rs", "s", "h")]
    observations = [
        make_obs("o" + str(i), "rs", attr_fact("s", "t", "x", "a" + str(i), "v", "q"))
        for i in range(1, 302)
    ]
    ledger = Ledger(runs=run_list, observations=observations, events=[])
    stub = Stub({"groups": []})
    claim_matcher.canonicalize(ledger, {"s": "h"}, model="m1", call=stub)

    assert len(stub.calls) == 2
    first_prompt = stub.calls[0][0][1]
    second_prompt = stub.calls[1][0][1]
    assert len(first_prompt.split("\n")) == 300
    assert second_prompt == "1. t \"x\": a301 = v | \"q\" | s"