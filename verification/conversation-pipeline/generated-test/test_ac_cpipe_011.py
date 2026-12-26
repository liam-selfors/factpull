# hotdocs-criterion: sha256:95749f1dc1227ef8f4a20883ad21ba8d33893436a07cab8a8a4844d645c17946
"""AC-CPIPE-011: lone surrogates a reader returns are replaced by U+FFFD
before chunking, the build neither fails nor skips the source, the cleaned
source is listed in ``replaced``, text without one reaches the model
unchanged, and prompt_version hashes the prompts and sorted schemas."""

import hashlib
import importlib.util
import json
import os
import sys
import types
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


CHANNELS_JSON = '[{"id": "C1", "name": "general"}]'

# Each escape is written as six characters: backslash, "u" and four hex digits.
USERS_JSON_ESCAPED = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada\\ud83d"}}]'
)
DAY_JSON_ESCAPED = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", '
    '"text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", '
    '"text": "Great \\ud83d news \\ud83d"},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", '
    '"text": "Half \\ude00 a smile"}]'
)

USERS_JSON_CLEAN = json.dumps(
    [{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": "Ada"}}]
)
DAY_JSON_CLEAN = json.dumps(
    [
        {"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},
        {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great  news "},
        {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half  a smile"},
    ]
)


def make_workspace(root, users_json, day_json):
    root.mkdir(parents=True, exist_ok=True)
    sources = root / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    zpath = sources / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", CHANNELS_JSON.encode("ascii"))
        zf.writestr("users.json", users_json.encode("ascii"))
        zf.writestr("general/2023-11-14.json", day_json.encode("ascii"))
    source = types.SimpleNamespace(
        source_id="sources/c.zip",
        path=str(zpath.resolve()),
        media_type="application/zip",
        content_hash=hashlib.sha256(zpath.read_bytes()).hexdigest(),
        kind="text",
        meta={},
    )
    return source


def make_stub(log):
    def stub(system, user, schema, *args, **kwargs):
        log.append((system, user))
        return {name: [] for name in schema.get("required", [])}

    return stub


def has_surrogate(text):
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


def as_lists(replaced):
    return [list(entry) for entry in replaced]


def load_fact_extractor():
    existing = sys.modules.get("fact_extractor")
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-extractor"
    path = base / "fact_extractor.py" if (base / "fact_extractor.py").is_file() else base / "fact_extractor" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_extractor")


def test_ac_cpipe_011(tmp_path):
    ws = tmp_path / "ws"
    source = make_workspace(ws, USERS_JSON_ESCAPED, DAY_JSON_ESCAPED)
    repo_root = str(ws)

    # No model: the build succeeds, counts all messages and lists the cleaning.
    build = conversation_pipeline.build_conversations([source], model=None, repo_root=repo_root)
    assert field(build, "messages") == 3
    assert list(field(build, "skipped")) == []
    assert as_lists(field(build, "replaced")) == [
        ["sources/c.zip", 4, "general/2023-11-14.json message 2"]
    ]

    # With a model: no lone surrogate reaches a prompt; U+FFFD does.
    prompts_escaped = []
    conversation_pipeline.build_conversations(
        [source], model="m", call=make_stub(prompts_escaped), repo_root=repo_root
    )
    assert prompts_escaped, "the stub was never called"
    for system, user in prompts_escaped:
        assert isinstance(system, str) and isinstance(user, str)
        assert not has_surrogate(system)
        assert not has_surrogate(user)
    users = [user for _, user in prompts_escaped]
    assert any("Great \ufffd news \ufffd" in u for u in users)
    assert any("Half \ufffd a smile" in u for u in users)

    # Text without a surrogate reaches the model unchanged.
    ws_clean = tmp_path / "ws_clean"
    source_clean = make_workspace(ws_clean, USERS_JSON_CLEAN, DAY_JSON_CLEAN)
    prompts_clean = []
    build_clean = conversation_pipeline.build_conversations(
        [source_clean], model="m", call=make_stub(prompts_clean), repo_root=str(ws_clean)
    )
    assert as_lists(field(build_clean, "replaced")) == []
    expected = [
        (system.replace("\ufffd", ""), user.replace("\ufffd", ""))
        for system, user in prompts_escaped
    ]
    assert prompts_clean == expected

    # prompt_version hashes the prompts and the schemas dumped with sort_keys.
    version = conversation_pipeline.prompt_version(repo_root)
    fe = load_fact_extractor()
    head = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    sorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)
    unsorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])
    expected_version = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted_version = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]
    assert version == expected_version
    assert version != unsorted_version