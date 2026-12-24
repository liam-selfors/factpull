# hotdocs-criterion: sha256:f6a3b738ce22eebc4da10b3e50df2a4b55835e81670c9a68aec7946f4006f01c
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _props(schema):
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict):
            return props
    return {}


def test_ac_cpipe_005_ledger_value_conflict(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    b_path = src_dir / "b.vtt"
    c_path = src_dir / "c.vtt"
    b_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n", encoding="utf-8"
    )
    c_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n", encoding="utf-8"
    )

    d = tmp_path / "d"
    d.mkdir()

    sources = [
        types.SimpleNamespace(
            source_id="sources/b.vtt",
            path=str(b_path),
            media_type="text/vtt",
            content_hash="hb",
        ),
        types.SimpleNamespace(
            source_id="sources/c.vtt",
            path=str(c_path),
            media_type="text/vtt",
            content_hash="hc",
        ),
    ]

    calls = []

    def stub(system, prompt, schema, model=None, cache_dir=None, **kwargs):
        calls.append(
            {
                "system": system,
                "prompt": prompt,
                "schema": schema,
                "model": model,
                "cache_dir": cache_dir,
            }
        )
        props = _props(schema)
        if "groups" in props:
            return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
        if "links" in props:
            return {"links": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": []}
        if "Price" in (prompt or ""):
            return {
                "facts": [
                    {
                        "kind": "attribute",
                        "entity_type": "decision",
                        "entity_name": "Price",
                        "attribute": "amount",
                        "value": "$5",
                        "value_type": "string",
                        "quote": "$5",
                        "confidence": 0.9,
                    }
                ]
            }
        return {
            "facts": [
                {
                    "kind": "attribute",
                    "entity_type": "decision",
                    "entity_name": "Cost",
                    "attribute": "amount",
                    "value": "$6",
                    "value_type": "string",
                    "quote": "$6",
                    "confidence": 0.9,
                }
            ]
        }

    result = conversation_pipeline.build_conversations(
        sources,
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        ledger_dir=str(d / "led"),
        now="2026-12-10T10:00:00Z",
    )

    group_calls = [c for c in calls if "groups" in _props(c["schema"])]
    assert len(group_calls) == 1
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}