# hotdocs-criterion: sha256:8d0cf973cafcaf299d775dc1fe3f86b64e0750f3cc7f8a642e75053660a953ba
import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import conversation_pipeline


SOURCE_ID = "sources/c.zip"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def tool_fact_extractor():
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-extractor"
    path = base / "fact_extractor.py" if (base / "fact_extractor.py").is_file() else base / "fact_extractor" / "__init__.py"
    existing = sys.modules.get("fact_extractor")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_extractor")


def build_workspace(root, escaped):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(parents=True, exist_ok=True)
    channels = '[{"id": "C1", "name": "general"}]'
    if escaped:
        display = '"Ada\\ud83d"'
        t2 = '"Great \\ud83d news \\ud83d"'
        t3 = '"Half \\ude00 a smile"'
    else:
        display = '"Ada"'
        t2 = '"Great  news "'
        t3 = '"Half  a smile"'
    users = ('[{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": '
             + display + '}}]')
    day = ('[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
           ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": ' + t2 + '},\n'
           ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": ' + t3 + '}]')
    zpath = root / "sources" / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", channels.encode("ascii"))
        zf.writestr("users.json", users.encode("ascii"))
        zf.writestr("general/2023-11-14.json", day.encode("ascii"))
    data = zpath.read_bytes()
    return SimpleNamespace(
        source_id=SOURCE_ID,
        path=str(zpath),
        media_type="application/zip",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )


def make_stub(recorded):
    def stub(system, user, schema, **kwargs):
        recorded.append((system, user))
        return {name: [] for name in schema.get("required", [])}
    return stub


def as_lists(replaced):
    return [list(entry) for entry in replaced]


def has_surrogate(text):
    return any("\ud800" <= ch <= "\udfff" for ch in text)


def test_build_without_model_replaces_and_reports(tmp_path):
    ws = tmp_path / "escaped"
    source = build_workspace(ws, escaped=True)
    result = conversation_pipeline.build_conversations([source], model=None, repo_root=str(ws))
    assert field(result, "messages") == 3
    assert list(field(result, "skipped")) == []
    assert as_lists(field(result, "replaced")) == [[SOURCE_ID, 4, "general/2023-11-14.json message 2"]]


def test_prompts_are_clean_and_unchanged_without_surrogates(tmp_path):
    ws = tmp_path / "escaped"
    source = build_workspace(ws, escaped=True)
    recorded = []
    conversation_pipeline.build_conversations(
        [source], model="m", call=make_stub(recorded), repo_root=str(ws))
    assert recorded, "the stub call was never made"
    for system, user in recorded:
        assert not has_surrogate(system)
        assert not has_surrogate(user)
    assert any("Great \ufffd news \ufffd" in s or "Great \ufffd news \ufffd" in u for s, u in recorded)
    assert any("Half \ufffd a smile" in s or "Half \ufffd a smile" in u for s, u in recorded)

    ws_plain = tmp_path / "plain"
    source_plain = build_workspace(ws_plain, escaped=False)
    recorded_plain = []
    result_plain = conversation_pipeline.build_conversations(
        [source_plain], model="m", call=make_stub(recorded_plain), repo_root=str(ws_plain))
    assert as_lists(field(result_plain, "replaced")) == []
    expected = [(s.replace("\ufffd", ""), u.replace("\ufffd", "")) for s, u in recorded]
    assert recorded_plain == expected


def test_prompt_version_hashes_sorted_schemas(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fe = tool_fact_extractor()
    head = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    sorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)
    unsorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])
    expected = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]
    version = conversation_pipeline.prompt_version()
    assert version == expected
    assert version != unsorted