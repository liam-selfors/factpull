# hotdocs-criterion: sha256:fbbc94b7d48b1428ce1fef86f589a6aae5fc3e684e6cc636929deca9af6b0e2d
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


def has_surrogate(text):
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


def build_workspace(root, with_escape):
    root = Path(root)
    (root / "sources").mkdir(parents=True, exist_ok=True)
    if with_escape:
        display = "Ada\ud83d"
        texts = ["We ship on Friday.", "Great \ud83d news \ud83d", "Half \ude00 a smile"]
    else:
        display = "Ada"
        texts = ["We ship on Friday.", "Great  news ", "Half  a smile"]
    channels = [{"id": "C1", "name": "general"}]
    users = [{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": display}}]
    day = [
        {"type": "message", "user": "U1", "ts": "1700000000.000100", "text": texts[0]},
        {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": texts[1]},
        {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": texts[2]},
    ]
    # ensure_ascii=True writes each lone surrogate as a six-character \uXXXX escape
    users_text = json.dumps(users, ensure_ascii=True)
    day_text = json.dumps(day, ensure_ascii=True)
    if with_escape:
        assert "\\ud83d" in day_text and "\\ude00" in day_text and "\\ud83d" in users_text
    zpath = root / "sources" / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", json.dumps(channels).encode("ascii"))
        zf.writestr("users.json", users_text.encode("ascii"))
        zf.writestr("general/2023-11-14.json", day_text.encode("ascii"))
    data = zpath.read_bytes()
    return types.SimpleNamespace(
        source_id="sources/c.zip",
        path=str(zpath.resolve()),
        media_type="application/zip",
        content_hash=hashlib.sha256(data).hexdigest(),
    )


def make_stub(record):
    def stub(system, user, schema, **kwargs):
        record.append((system, user))
        return {name: [] for name in schema.get("required", [])}

    return stub


def replaced_of(build):
    return [list(r) for r in field(build, "replaced")]


def test_ac_cpipe_011(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    src = build_workspace(ws, with_escape=True)
    repo_root = str(ws)

    # No model: build succeeds, nothing skipped, surrogates counted and located.
    build = conversation_pipeline.build_conversations([src], model=None, repo_root=repo_root)
    assert field(build, "messages") == 3
    assert list(field(build, "skipped")) == []
    assert replaced_of(build) == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # With a stub model call: prompts carry U+FFFD, never a lone surrogate.
    escaped_prompts = []
    build2 = conversation_pipeline.build_conversations(
        [src], model="m", call=make_stub(escaped_prompts), repo_root=repo_root
    )
    assert escaped_prompts, "the stub call was never made"
    for system, user in escaped_prompts:
        assert not has_surrogate(system)
        assert not has_surrogate(user)
    assert any(
        "Great \ufffd news \ufffd" in user and "Half \ufffd a smile" in user
        for _, user in escaped_prompts
    ) or (
        any("Great \ufffd news \ufffd" in user for _, user in escaped_prompts)
        and any("Half \ufffd a smile" in user for _, user in escaped_prompts)
    )
    assert replaced_of(build2) == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # Same workspace without the escapes: nothing replaced, prompts equal the
    # escaped ones with every U+FFFD removed.
    ws_plain = tmp_path / "ws_plain"
    ws_plain.mkdir()
    src_plain = build_workspace(ws_plain, with_escape=False)
    plain_prompts = []
    build3 = conversation_pipeline.build_conversations(
        [src_plain], model="m", call=make_stub(plain_prompts), repo_root=str(ws_plain)
    )
    assert replaced_of(build3) == []
    expected = [
        (system.replace("\ufffd", ""), user.replace("\ufffd", ""))
        for system, user in escaped_prompts
    ]
    assert plain_prompts == expected

    # prompt_version
    pv = conversation_pipeline.prompt_version(repo_root)
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-extractor"
    fe_path = base / "fact_extractor.py"
    if not fe_path.is_file():
        fe_path = base / "fact_extractor" / "__init__.py"
    existing = sys.modules.get("fact_extractor")
    if (
        existing is not None
        and getattr(existing, "__file__", None)
        and os.path.realpath(existing.__file__) == os.path.realpath(str(fe_path))
    ):
        fe = existing
    else:
        fe = load_module(str(fe_path), "fact_extractor")

    head = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    sorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)
    unsorted_text = head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])
    expected_pv = hashlib.sha256(sorted_text.encode("utf-8")).hexdigest()[:12]
    unsorted_pv = hashlib.sha256(unsorted_text.encode("utf-8")).hexdigest()[:12]
    assert pv == expected_pv
    assert pv != unsorted_pv