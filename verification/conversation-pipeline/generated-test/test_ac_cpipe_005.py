# hotdocs-criterion: sha256:8fe864d6099476b125f8f3dd9281d214685c16ef2401bf5f752f76221eab3cc0
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_005_ledger_value_conflict_from_merged_claim(tmp_path):
    src = tmp_path / "src"
    (src / "sources").mkdir(parents=True)
    b_path = src / "sources" / "b.vtt"
    c_path = src / "sources" / "c.vtt"
    b_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5.\n",
        encoding="utf-8",
    )
    c_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Cost is $6.\n",
        encoding="utf-8",
    )

    d = tmp_path / "d"
    d.mkdir()
    assert list(d.iterdir()) == []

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
        props = {}
        if isinstance(schema, dict):
            props = schema.get("properties") or {}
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

    group_calls = [
        c
        for c in calls
        if isinstance(c["schema"], dict)
        and "groups" in (c["schema"].get("properties") or {})
    ]
    assert len(group_calls) == 1, calls
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}