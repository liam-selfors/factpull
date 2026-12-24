# hotdocs-criterion: sha256:c30112544bf086c58bc38c79aad79ccf53f185bfbf81e57b537fec35ed525f62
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


def _tool_fact_extractor():
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-extractor"
    flat = base / "fact_extractor.py"
    path = flat if flat.is_file() else base / "fact_extractor" / "__init__.py"
    existing = sys.modules.get("fact_extractor")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_extractor")


CHANNELS = '[{"id": "C1", "name": "general"}]'

USERS_ESC = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada\\ud83d"}}]'
)
USERS_PLAIN = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada"}}]'
)

DAY_ESC = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great \\ud83d news \\ud83d"},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half \\ude00 a smile"}]'
)
DAY_PLAIN = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great  news "},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half  a smile"}]'
)


def _make_workspace(root, users_text, day_text):
    root.mkdir(parents=True, exist_ok=True)
    sources = root / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    zpath = sources / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", CHANNELS.encode("ascii"))
        zf.writestr("users.json", users_text.encode("ascii"))
        zf.writestr("general/2023-11-14.json", day_text.encode("ascii"))
    digest = hashlib.sha256(zpath.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/c.zip",
        kind="text",
        path=str(zpath.resolve()),
        content_hash=digest,
        media_type="application/zip",
        meta={},
    )
    return source


def _make_stub(recorded):
    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        recorded.append((system, user))
        return {name: [] for name in schema.get("required", [])}

    return stub


def _has_surrogate(text):
    return any("\ud800" <= ch <= "\udfff" for ch in text)


def test_ac_cpipe_011(tmp_path):
    ws_esc = tmp_path / "ws_esc"
    source = _make_workspace(ws_esc, USERS_ESC, DAY_ESC)
    repo_root = str(ws_esc)

    # model=None: no raise, 3 messages, nothing skipped, one replaced entry
    build = conversation_pipeline.build_conversations([source], model=None, repo_root=repo_root)
    assert field(build, "messages") == 3
    assert list(field(build, "skipped")) == []
    replaced = [list(r) for r in field(build, "replaced")]
    assert replaced == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # model="m" with stub call: prompts cleaned
    recorded_esc = []
    source_again = _make_workspace(ws_esc, USERS_ESC, DAY_ESC)
    conversation_pipeline.build_conversations(
        [source_again], model="m", call=_make_stub(recorded_esc), repo_root=repo_root
    )
    assert recorded_esc, "the stub call was never made"
    for system, user in recorded_esc:
        assert not _has_surrogate(system)
        assert not _has_surrogate(user)
    all_prompts = [s for pair in recorded_esc for s in pair]
    assert any("Great \ufffd news \ufffd" in p for p in all_prompts)
    assert any("Half \ufffd a smile" in p for p in all_prompts)

    # The same workspace without the escapes: nothing replaced, same prompts minus U+FFFD
    ws_plain = tmp_path / "ws_plain"
    source_plain = _make_workspace(ws_plain, USERS_PLAIN, DAY_PLAIN)
    recorded_plain = []
    build_plain = conversation_pipeline.build_conversations(
        [source_plain], model="m", call=_make_stub(recorded_plain), repo_root=str(ws_plain)
    )
    assert list(field(build_plain, "replaced")) == []
    expected = [(s.replace("\ufffd", ""), u.replace("\ufffd", "")) for s, u in recorded_esc]
    assert recorded_plain == expected

    # prompt_version
    fe = _tool_fact_extractor()
    base_text = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    sorted_text = base_text + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)
    unsorted_text = base_text + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])
    expected_version = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted_version = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]
    version = conversation_pipeline.prompt_version(repo_root)
    assert version == expected_version
    assert version != unsorted_version