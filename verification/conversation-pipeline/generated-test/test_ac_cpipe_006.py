# hotdocs-criterion: sha256:538bac66dc3984e8f63b2c43c6a083bea4afe251dbef6a60230e60b1d156daee
import copy
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada Lovelace>The case material is plastic.\n"


def _schema_of(args, kwargs):
    if "schema" in kwargs and isinstance(kwargs["schema"], dict):
        return kwargs["schema"]
    if len(args) >= 3 and isinstance(args[2], dict):
        return args[2]
    for a in list(args) + list(kwargs.values()):
        if isinstance(a, dict) and isinstance(a.get("properties"), dict):
            return a
    return {}


def test_ac_cpipe_006_ledger_parties_and_cross_source(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(VTT, encoding="utf-8")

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

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        schema = _schema_of(args, kwargs)
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        if "links" in props:
            return {"links": []}
        if "checks" in props:
            return copy.deepcopy(
                {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
            )
        return copy.deepcopy(
            {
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
        )

    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        ledger_dir=str(d / "led"),
        now="2026-12-12T10:00:00Z",
        tables=[table],
    )

    assert calls, "the stub call was never used"

    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "parties") == 1
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"cross_source": 1}

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "party" in names
    assert "party_member" in names