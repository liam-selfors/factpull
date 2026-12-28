# hotdocs-criterion: sha256:80ee03a1ef4f2d4a9fbc46e6ca0952ada90eefcfb42be1a6140a201edaa7b38a
import hashlib
import importlib.util
import json
import os
import sys
import zipfile
from pathlib import Path

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_tool_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


class Source:
    def __init__(self, source_id, path, media_type):
        self.source_id = source_id
        self.path = path
        self.media_type = media_type
        self.content_hash = None


CHANNELS_JSON = '[{"id": "C1", "name": "general"}]'

USERS_ESCAPED = r'[{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": "Ada\ud83d"}}]'
USERS_CLEAN = '[{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": "Ada"}}]'

DAY_ESCAPED = (
    r'[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},'
    r' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great \ud83d news \ud83d"},'
    r' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half \ude00 a smile"}]'
)
DAY_CLEAN = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great  news "},'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half  a smile"}]'
)


def make_workspace(root, users_json, day_json):
    sources = root / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    zpath = sources / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", CHANNELS_JSON.encode("utf-8"))
        zf.writestr("users.json", users_json.encode("utf-8"))
        zf.writestr("general/2023-11-14.json", day_json.encode("utf-8"))
    return Source("sources/c.zip", str(zpath.resolve()), "application/zip")


def make_stub(recorded):
    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        recorded.append(system)
        recorded.append(user)
        return {name: [] for name in schema.get("required", [])}
    return stub


def has_surrogate(text):
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


def as_lists(items):
    return [list(item) for item in items]


def test_ac_cpipe_011(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    repo = str(repo_root)

    # Sanity: the escaped export really holds lone surrogates once parsed.
    assert has_surrogate(json.loads(DAY_ESCAPED)[1]["text"])

    source = make_workspace(tmp_path / "ws1", USERS_ESCAPED, DAY_ESCAPED)

    # Scenario 1: no model.
    result = conversation_pipeline.build_conversations([source], model=None, repo_root=repo)
    assert field(result, "messages") == 3
    assert as_lists(field(result, "skipped")) == []
    assert as_lists(field(result, "replaced")) == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # Scenario 2: with a stub model call.
    recorded = []
    conversation_pipeline.build_conversations(
        [source], model="m", call=make_stub(recorded), repo_root=repo
    )
    assert recorded, "the stub call was never made"
    for prompt in recorded:
        assert isinstance(prompt, str)
        assert not has_surrogate(prompt)
    assert any("Great \ufffd news \ufffd" in p for p in recorded)
    assert any("Half \ufffd a smile" in p for p in recorded)

    # Scenario 3: the same export without the escapes.
    clean_source = make_workspace(tmp_path / "ws2", USERS_CLEAN, DAY_CLEAN)
    recorded_clean = []
    clean_result = conversation_pipeline.build_conversations(
        [clean_source], model="m", call=make_stub(recorded_clean), repo_root=repo
    )
    assert as_lists(field(clean_result, "replaced")) == []
    assert recorded_clean == [p.replace("\ufffd", "") for p in recorded]

    # Scenario 4: prompt_version.
    fact_extractor = load_tool_dependency("fact-extractor")
    head = fact_extractor.SYSTEM_PROMPT + "\n" + fact_extractor.LINK_PROMPT + "\n"
    sorted_text = head + json.dumps([fact_extractor.SCHEMA, fact_extractor.LINK_SCHEMA], sort_keys=True)
    unsorted_text = head + json.dumps([fact_extractor.SCHEMA, fact_extractor.LINK_SCHEMA])
    expected = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]

    version = conversation_pipeline.prompt_version(repo)
    assert version == expected
    assert version != unsorted