# hotdocs-criterion: sha256:d34bc09f35f4f232c454ad62704f94673244aa85b7ca9c06110912c493971ff4
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_ac_cpipe_005_ledger_value_conflict_from_merged_claims(tmp_path):
    src_root = tmp_path / "work"
    b_path = src_root / "sources" / "b.vtt"
    c_path = src_root / "sources" / "c.vtt"
    _write(b_path, "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n")
    _write(c_path, "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n")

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
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
        if "links" in props:
            return {"links": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": []}
        if "Price" in str(prompt):
            return {"facts": [{"kind": "attribute", "entity_type": "decision",
                               "entity_name": "Price", "attribute": "amount", "value": "$5",
                               "value_type": "string", "quote": "$5", "confidence": 0.9}]}
        return {"facts": [{"kind": "attribute", "entity_type": "decision",
                           "entity_name": "Cost", "attribute": "amount", "value": "$6",
                           "value_type": "string", "quote": "$6", "confidence": 0.9}]}

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, cache_dir=str(d / "llm"),
        ledger_dir=str(d / "led"), now="2026-12-10T10:00:00Z")

    group_calls = [
        c for c in calls
        if isinstance(c["schema"], dict) and "groups" in c["schema"].get("properties", {})
    ]
    assert len(group_calls) == 1
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}