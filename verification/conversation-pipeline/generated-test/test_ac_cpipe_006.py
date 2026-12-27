# hotdocs-criterion: sha256:50c7442acdfededf21b4e10376245705bf1d128d5cdfe505ef8430f0d43740d3
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada Lovelace>The case material is plastic.\n"


def make_stub(calls):
    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        props = {}
        if isinstance(schema, dict):
            props = schema.get("properties", {}) or {}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        if "links" in props:
            return {"links": []}
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        return {"facts": [{"kind": "entity", "entity_type": "decision", "entity_name": "case material",
                           "quote": "case material is plastic", "confidence": 0.9}]}
    return stub


def test_ac_cpipe_006_ledger_parties_and_cross_source(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    d = tmp_path / "d"
    d.mkdir()

    source = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path),
                                   media_type="text/vtt", content_hash="h")
    table = {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
             "rows": [["case material", "rubber"]]}
    calls = []
    stub = make_stub(calls)

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(d / "led"),
        now="2026-12-12T10:00:00Z", tables=[table])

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