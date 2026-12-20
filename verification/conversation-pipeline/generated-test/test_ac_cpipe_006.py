# hotdocs-criterion: sha256:1ae2c925303851439584a7d47a4b23be546d08954fc48fc3c8574cc5b923526c
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada Lovelace>The case material is plastic.\n"


def _find_schema(args, kwargs):
    candidates = list(args) + list(kwargs.values())
    for value in candidates:
        if isinstance(value, dict) and isinstance(value.get("properties"), dict):
            return value
    return {}


def test_ac_cpipe_006_ledger_parties_and_cross_source(tmp_path):
    src_dir = tmp_path / "src" / "sources"
    src_dir.mkdir(parents=True)
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))

    d = tmp_path / "d"
    d.mkdir()
    assert list(d.iterdir()) == []

    source = types.SimpleNamespace(
        source_id="sources/b.vtt",
        path=str(vtt_path),
        media_type="text/vtt",
        content_hash="h",
    )

    table = {
        "source_id": "sources/spec.csv",
        "entity": "spec",
        "columns": ["item", "choice"],
        "rows": [["case material", "rubber"]],
    }

    recorded = []

    def stub(*args, **kwargs):
        recorded.append((args, kwargs))
        properties = _find_schema(args, kwargs).get("properties", {})
        if "groups" in properties:
            return {"groups": []}
        if "pairs" in properties:
            return {"pairs": []}
        if "links" in properties:
            return {"links": []}
        if "checks" in properties:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "decision",
                    "entity_name": "case material",
                    "quote": "case material is plastic",
                    "confidence": 0.9,
                }
            ]
        }

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        ledger_dir=str(d / "led"),
        now="2026-12-12T10:00:00Z",
        tables=[table],
    )

    assert recorded, "the stub call was never invoked"

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "parties") == 1
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"cross_source": 1}

    model = field(result, "model")
    names = [field(entity_type, "name") for entity_type in field(model, "entity_types")]
    assert "party" in names
    assert "party_member" in names