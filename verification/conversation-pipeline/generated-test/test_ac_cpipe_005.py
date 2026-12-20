# hotdocs-criterion: sha256:2fcbd1b3ce6c91ad3779b687c920d3d8d6572e34f3ac6eba132b23eb6adcf5ea
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PRICE_FACTS = {"facts": [{"kind": "attribute", "entity_type": "decision", "entity_name": "Price",
                          "attribute": "amount", "value": "$5", "value_type": "string",
                          "quote": "$5", "confidence": 0.9}]}
COST_FACTS = {"facts": [{"kind": "attribute", "entity_type": "decision", "entity_name": "Cost",
                         "attribute": "amount", "value": "$6", "value_type": "string",
                         "quote": "$6", "confidence": 0.9}]}


def test_ac_cpipe_005_ledger_matching_uses_model_and_reports_value_conflict(tmp_path):
    src = tmp_path / "workspace" / "sources"
    src.mkdir(parents=True)
    b_path = src / "b.vtt"
    c_path = src / "c.vtt"
    b_path.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n", encoding="utf-8")
    c_path.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n", encoding="utf-8")

    d = tmp_path / "d"
    d.mkdir()

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(b_path),
                              media_type="text/vtt", content_hash="hb"),
        types.SimpleNamespace(source_id="sources/c.vtt", path=str(c_path),
                              media_type="text/vtt", content_hash="hc"),
    ]

    calls = []

    def stub(system, prompt, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "prompt": prompt, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in properties:
            return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
        if "links" in properties:
            return {"links": []}
        if "pairs" in properties:
            return {"pairs": []}
        if "checks" in properties:
            return {"checks": []}
        if "Price" in prompt:
            return {"facts": [dict(item) for item in PRICE_FACTS["facts"]]}
        return {"facts": [dict(item) for item in COST_FACTS["facts"]]}

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, cache_dir=str(d / "llm"), ledger_dir=str(d / "led"),
        now="2026-12-10T10:00:00Z")

    group_calls = [c for c in calls
                   if isinstance(c["schema"], dict) and "groups" in c["schema"].get("properties", {})]
    assert len(group_calls) == 1
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}