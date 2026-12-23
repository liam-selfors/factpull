# hotdocs-criterion: sha256:053a66398684f34e866d6457fae3f15eb89c45ceb1d3a70c4e1dfafac1552563
import fact_ledger


def _fact():
    return {
        "kind": "entity",
        "entity_type": "person",
        "entity_name": "Zo\u00eb",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 3},
            "quote": "Zo\u00eb",
            "confidence": 0.9,
        },
    }


def _run():
    return {
        "run_id": "r1",
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d",
        "started_at": "2026-12-09T10:00:00Z",
    }


def test_ac_led_003_utf8_round_trip(tmp_path):
    d = tmp_path
    f = _fact()
    r1 = _run()
    o1 = {
        "observation_id": fact_ledger.observation_id("r1", f),
        "run_id": "r1",
        "claim_key": fact_ledger.claim_key(f),
        "fact": f,
        "message_id": None,
    }

    led = d / "led"
    fact_ledger.append(str(led), [r1], [o1], [])

    assert fact_ledger.observation_id("r1", f) == "d8684ebdfc04ac60"

    text = (led / "observations.jsonl").read_bytes().decode("utf-8")
    assert "Zo\u00eb" in text
    lowered = text.lower()
    assert "\\u00eb" not in lowered
    assert "\\u0308" not in lowered

    result = fact_ledger.read(str(led))
    assert (result == fact_ledger.Ledger(runs=[r1], observations=[o1], events=[])) is True
    assert (result == fact_ledger.Ledger(runs=[r1], observations=[], events=[])) is False