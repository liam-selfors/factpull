# hotdocs-criterion: sha256:1daadb285cef4cda3196f01870a09b54a696d054c2435f933b9e569ae9b81969
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


B_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n"
C_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n"


def _make_stub(calls):
    def stub(system, prompt, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "prompt": prompt, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
        if "links" in props:
            return {"links": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": []}
        if "Price" in prompt:
            return {"facts": [{"kind": "attribute", "entity_type": "decision",
                               "entity_name": "Price", "attribute": "amount",
                               "value": "$5", "value_type": "string",
                               "quote": "$5", "confidence": 0.9}]}
        return {"facts": [{"kind": "attribute", "entity_type": "decision",
                           "entity_name": "Cost", "attribute": "amount",
                           "value": "$6", "value_type": "string",
                           "quote": "$6", "confidence": 0.9}]}
    return stub


def test_ac_cpipe_005(tmp_path):
    ws = tmp_path / "ws" / "sources"
    ws.mkdir(parents=True)
    b_path = ws / "b.vtt"
    c_path = ws / "c.vtt"
    b_path.write_bytes(B_TEXT.encode("utf-8"))
    c_path.write_bytes(C_TEXT.encode("utf-8"))

    d = tmp_path / "d"
    d.mkdir()

    sources = [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(b_path),
                              media_type="text/vtt", content_hash="hb"),
        types.SimpleNamespace(source_id="sources/c.vtt", path=str(c_path),
                              media_type="text/vtt", content_hash="hc"),
    ]

    calls = []
    stub = _make_stub(calls)

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, cache_dir=str(d / "llm"),
        ledger_dir=str(d / "led"), now="2026-12-10T10:00:00Z")

    group_calls = [c for c in calls
                   if isinstance(c["schema"], dict)
                   and "groups" in c["schema"].get("properties", {})]
    assert len(group_calls) == 1
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}