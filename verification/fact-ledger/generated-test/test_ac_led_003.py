# hotdocs-criterion: sha256:e821dc244a7fab445e1e0c1bc0400220ee6969d44213aebf6dc8f193e1841354
"""AC-LED-003: append/read round-trip non-ASCII text exactly as the Files section states."""

import fact_ledger


ZOE = "Zo\u00eb"


def _fact():
    return {
        "kind": "entity",
        "entity_type": "person",
        "entity_name": ZOE,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 3},
            "quote": ZOE,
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


def test_ac_led_003_non_ascii_round_trip(tmp_path):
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

    # Then observation_id("r1", f) is "d8684ebdfc04ac60"
    assert fact_ledger.observation_id("r1", f) == "d8684ebdfc04ac60"

    # And observations.jsonl, read as UTF-8, contains "Zoë" and no escape for "ë"
    text = (led / "observations.jsonl").read_bytes().decode("utf-8")
    assert ZOE in text
    assert "\\u00eb" not in text.lower()

    # And read(d/"led") == Ledger(runs=[r1], observations=[o1], events=[])
    got = fact_ledger.read(str(led))
    expected = fact_ledger.Ledger(runs=[_run()], observations=[o1], events=[])
    assert (got == expected) is True

    # and read(d/"led") == Ledger(runs=[r1], observations=[], events=[]) is False
    other = fact_ledger.Ledger(runs=[_run()], observations=[], events=[])
    assert (fact_ledger.read(str(led)) == other) is False