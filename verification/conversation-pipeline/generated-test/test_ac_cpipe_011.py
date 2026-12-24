# hotdocs-criterion: sha256:95749f1dc1227ef8f4a20883ad21ba8d33893436a07cab8a8a4844d645c17946
"""AC-CPIPE-011: lone surrogates from a reader are replaced by U+FFFD before chunking."""

import hashlib
import importlib.util
import json
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


CHANNELS_TEXT = '[{"id": "C1", "name": "general"}]'

USERS_ESCAPED = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada' + "\\" + 'ud83d"}}]'
)
USERS_CLEAN = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada"}}]'
)

BS = "\\"

DAY_ESCAPED = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great '
    + BS + 'ud83d news ' + BS + 'ud83d"},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half '
    + BS + 'ude00 a smile"}]'
)
DAY_CLEAN = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great  news "},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half  a smile"}]'
)


def make_workspace(root, users_text, day_text):
    root = Path(root)
    (root / "sources").mkdir(parents=True, exist_ok=True)
    zip_path = root / "sources" / "c.zip"
    with zipfile.ZipFile(str(zip_path), "w") as zf:
        zf.writestr("channels.json", CHANNELS_TEXT.encode("ascii"))
        zf.writestr("users.json", users_text.encode("ascii"))
        zf.writestr("general/2023-11-14.json", day_text.encode("ascii"))
    data = zip_path.read_bytes()
    return SimpleNamespace(
        source_id="sources/c.zip",
        path=str(zip_path.resolve()),
        media_type="application/zip",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )


def make_stub(prompts):
    def stub(system_prompt, user_prompt, schema, **kwargs):
        prompts.append(system_prompt)
        prompts.append(user_prompt)
        return {name: [] for name in schema.get("required", [])}

    return stub


def has_surrogate(text):
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


def load_fact_extractor():
    gen = next(
        p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-extractor"
    path = base / "fact_extractor.py"
    if not path.is_file():
        path = base / "fact_extractor" / "__init__.py"
    existing = sys.modules.get("fact_extractor")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_extractor")


def test_ac_cpipe_011(tmp_path):
    ws = tmp_path / "ws"
    source = make_workspace(ws, USERS_ESCAPED, DAY_ESCAPED)
    repo_root = str(ws)

    # Without a model: no failure, nothing skipped, the source listed in replaced.
    build = conversation_pipeline.build_conversations(
        [source], model=None, repo_root=repo_root
    )
    assert field(build, "messages") == 3
    assert list(field(build, "skipped")) == []
    replaced = [list(r) for r in field(build, "replaced")]
    assert replaced == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # With a stub model call: prompts carry U+FFFD, never a lone surrogate.
    prompts_escaped = []
    conversation_pipeline.build_conversations(
        [source], model="m", call=make_stub(prompts_escaped), repo_root=repo_root
    )
    assert prompts_escaped, "the stub call was never made"
    for p in prompts_escaped:
        assert not has_surrogate(p)
    assert any("Great \ufffd news \ufffd" in p for p in prompts_escaped)
    assert any("Half \ufffd a smile" in p for p in prompts_escaped)

    # The same export without escapes: nothing replaced, prompts unchanged.
    ws_clean = tmp_path / "ws_clean"
    clean_source = make_workspace(ws_clean, USERS_CLEAN, DAY_CLEAN)
    prompts_clean = []
    clean_build = conversation_pipeline.build_conversations(
        [clean_source], model="m", call=make_stub(prompts_clean), repo_root=str(ws_clean)
    )
    assert list(field(clean_build, "replaced")) == []
    assert prompts_clean == [p.replace("\ufffd", "") for p in prompts_escaped]

    # prompt_version
    fe = load_fact_extractor()
    head = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    sorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)
    unsorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])
    expected = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted_hash = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]

    version = conversation_pipeline.prompt_version(repo_root=repo_root)
    assert version == expected
    assert version != unsorted_hash