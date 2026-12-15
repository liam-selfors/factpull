# hotdocs-criterion: sha256:c1f534a5e2cc958d06a1253a744e2e23662e6de77d5fcc9dada044f083e23fb8
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5. Cost is $6.\n"


def _make_stub(calls):
    def stub(system, prompt, schema, *args, **kwargs):
        model = kwargs.get("model", args[0] if len(args) > 0 else None)
        cache_dir = kwargs.get("cache_dir", args[1] if len(args) > 1 else None)
        calls.append(
            {
                "system": system,
                "prompt": prompt,
                "schema": schema,
                "model": model,
                "cache_dir": cache_dir,
            }
        )
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": [{"members": [1, 2], "confidence": 0.9}]}
        if "links" in props:
            return {"links": []}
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
                },
                {
                    "kind": "attribute",
                    "entity_type": "decision",
                    "entity_name": "Cost",
                    "attribute": "amount",
                    "value": "$6",
                    "value_type": "string",
                    "quote": "$6",
                    "confidence": 0.9,
                },
            ]
        }

    return stub


def test_ac_cpipe_005(tmp_path_factory):
    src_dir = tmp_path_factory.mktemp("src")
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(VTT, encoding="utf-8")

    d = tmp_path_factory.mktemp("d")
    assert list(d.iterdir()) == []

    source = types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(vtt_path),
        media_type="text/vtt",
        content_hash="h",
    )

    calls = []
    stub = _make_stub(calls)

    result = conversation_pipeline.build_conversations(
        [source],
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
        and "groups" in c["schema"].get("properties", {})
    ]
    assert len(group_calls) == 1, calls
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}