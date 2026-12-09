# hotdocs-criterion: sha256:05546fc85df1997508e86d6c4ea5f588bd663a19df5cf3b63f8a8c6def845e24
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REPLY = {"facts": [
    {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
     "quote": "Fred owns the plan", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "x",
     "quote": "not there", "confidence": 0.9},
]}


def make_sources(tmp_path):
    src = tmp_path / "sources"
    src.mkdir()
    vtt = src / "b.vtt"
    vtt.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n", encoding="utf-8")
    csv = src / "a.csv"
    csv.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zf = src / "c.zip"
    zf.write_bytes(b"this is not a zip file")
    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip"),
    ]


def make_stub(log_path):
    def stub(system, user, schema, *args, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("call\n")
        return {"facts": [dict(item) for item in REPLY["facts"]]}
    return stub


def read_calls(log_path):
    if not log_path.exists():
        return 0
    return len([line for line in log_path.read_text(encoding="utf-8").splitlines() if line])


def test_no_model_means_no_call_and_counts(tmp_path):
    sources = make_sources(tmp_path)
    log_path = tmp_path / "calls.log"
    stub = make_stub(log_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = conversation_pipeline.build_conversations(
        sources, model=None, call=stub, repo_root=str(repo_root))

    assert read_calls(log_path) == 0
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 0
    assert field(result, "rejected") == 0


def test_with_model_counts_facts_and_rejections(tmp_path):
    sources = make_sources(tmp_path)
    log_path = tmp_path / "calls.log"
    stub = make_stub(log_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    result = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root))

    assert read_calls(log_path) >= 1
    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1
    assert field(result, "rejected") == 1