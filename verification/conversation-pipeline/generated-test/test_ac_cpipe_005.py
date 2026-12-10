# hotdocs-criterion: sha256:d2fc0088cb718b22e7db057de407957fec78696359cbe167e491e8b6e3510104
import copy
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Price is $5. Cost is $6.\n"

GROUPS_REPLY = {"groups": [{"members": [1, 2], "confidence": 0.9}]}
LINKS_REPLY = {"links": []}
FACTS_REPLY = {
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


def _props(schema):
    if isinstance(schema, dict):
        props = schema.get("properties")
        if isinstance(props, dict):
            return props
    return {}


def test_ac_cpipe_005_ledger_receives_extractions_and_detects_value_conflict(tmp_path):
    src_dir = tmp_path / "src" / "sources"
    src_dir.mkdir(parents=True)
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(VTT, encoding="utf-8")

    d = tmp_path / "d"
    d.mkdir()

    source = types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(vtt_path),
        media_type="text/vtt",
        content_hash="h",
    )

    calls = []

    def stub(system, prompt, schema, model=None, cache_dir=None, **kwargs):
        calls.append(
            {
                "system": system,
                "prompt": prompt,
                "schema": copy.deepcopy(schema),
                "model": model,
                "cache_dir": cache_dir,
            }
        )
        props = _props(schema)
        if "groups" in props:
            return copy.deepcopy(GROUPS_REPLY)
        if "links" in props:
            return copy.deepcopy(LINKS_REPLY)
        return copy.deepcopy(FACTS_REPLY)

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        cache_dir=str(d / "llm"),
        ledger_dir=str(d / "led"),
        now="2026-12-10T10:00:00Z",
    )

    group_calls = [c for c in calls if "groups" in _props(c["schema"])]
    assert len(group_calls) == 1, calls
    assert group_calls[0]["model"] == "m"
    assert group_calls[0]["cache_dir"] == str(d / "llm")

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"value_conflict": 1}