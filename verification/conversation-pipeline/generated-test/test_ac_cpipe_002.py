# hotdocs-criterion: sha256:baa9a0555e89ee51b2edb81cd88d4824318edba63f2c511b937d195fb09724fb
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REPLY = {
    "facts": [
        {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": "Prepare plan",
            "quote": "Fred owns the plan",
            "confidence": 0.9,
        },
        {
            "kind": "entity",
            "entity_type": "risk",
            "entity_name": "x",
            "quote": "not there",
            "confidence": 0.9,
        },
    ]
}


def _make_sources(tmp_path):
    src_dir = tmp_path / "work" / "sources"
    src_dir.mkdir(parents=True)
    vtt = src_dir / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = src_dir / "a.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    zf = src_dir / "c.zip"
    zf.write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]


def _make_stub(log_path):
    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(repr(user)[:200].replace("\n", " ") + "\n")
        return {"facts": [dict(item) for item in REPLY["facts"]]}

    return stub


def _calls(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_cpipe_002_counts_and_no_model_call(tmp_path):
    sources = _make_sources(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "stub-calls.log"
    stub = _make_stub(log_path)

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root)
    )
    assert _calls(log_path) == []
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0
    assert dict(field(result, "rejected_by_reason")) == {}

    result2 = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root)
    )
    assert len(_calls(log_path)) >= 1
    assert field(result2, "sources") == 1
    assert field(result2, "conversations") == 1
    assert field(result2, "messages") == 1
    assert field(result2, "facts") == 1
    assert field(result2, "rejected") == 1
    assert dict(field(result2, "rejected_by_reason")) == {"span_not_found": 1}