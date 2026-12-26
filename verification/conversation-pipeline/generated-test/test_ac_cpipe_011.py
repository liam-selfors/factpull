# hotdocs-criterion: sha256:376b4b4ef27a395e473a2f3f3a1399204b1484f2a36edc3a712fac17a793d39f
import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import conversation_pipeline


SOURCE_ID = "sources/c.zip"

CHANNELS_JSON = '[{"id": "C1", "name": "general"}]'

USERS_ESCAPED = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada\\ud83d"}}]'
)
USERS_CLEAN = (
    '[{"id": "U1", "name": "ada", "real_name": "Ada", '
    '"profile": {"display_name": "Ada"}}]'
)

DAY_ESCAPED = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great \\ud83d news \\ud83d"},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half \\ude00 a smile"}]'
)
DAY_CLEAN = (
    '[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great  news "},\n'
    ' {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half  a smile"}]'
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class Src:
    def __init__(self, source_id, path, media_type):
        self.source_id = source_id
        self.path = path
        self.media_type = media_type


def make_workspace(root, users_text, day_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    zpath = root / "sources" / "c.zip"
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", CHANNELS_JSON.encode("utf-8"))
        zf.writestr("users.json", users_text.encode("utf-8"))
        zf.writestr("general/2023-11-14.json", day_text.encode("utf-8"))
    return Src(SOURCE_ID, str(zpath.resolve()), "application/zip")


def make_stub(prompts):
    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        prompts.append(system)
        prompts.append(user)
        return {name: [] for name in schema["required"]}
    return stub


def has_surrogate(text):
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


def test_ac_cpipe_011(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    escaped_ws = tmp_path / "escaped"
    src = make_workspace(escaped_ws, USERS_ESCAPED, DAY_ESCAPED)

    # Without a model: no raise, three messages, nothing skipped, one replaced entry.
    build = conversation_pipeline.build_conversations([src], model=None)
    assert field(build, "messages") == 3
    assert list(field(build, "skipped")) == []
    replaced = [list(r) for r in field(build, "replaced")]
    assert replaced == [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

    # With a stub model: no surrogate reaches a prompt; U+FFFD stands in.
    prompts_escaped = []
    conversation_pipeline.build_conversations(
        [src], model="m", call=make_stub(prompts_escaped))
    assert prompts_escaped
    for p in prompts_escaped:
        assert not has_surrogate(p)
    assert any(("Great \ufffd news \ufffd" in p) and ("Half \ufffd a smile" in p)
               for p in prompts_escaped)

    # Clean workspace: nothing replaced, prompts equal the cleaned ones minus U+FFFD.
    clean_ws = tmp_path / "clean"
    clean_src = make_workspace(clean_ws, USERS_CLEAN, DAY_CLEAN)
    prompts_clean = []
    clean_build = conversation_pipeline.build_conversations(
        [clean_src], model="m", call=make_stub(prompts_clean))
    assert list(field(clean_build, "replaced")) == []
    assert prompts_clean == [p.replace("\ufffd", "") for p in prompts_escaped]

    # prompt_version: hash of fact-extractor's prompts and sorted-key schemas.
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents
               if p.name == "gen")
    base = gen / "fact-extractor"
    fe_path = base / "fact_extractor.py"
    if not fe_path.is_file():
        fe_path = base / "fact_extractor" / "__init__.py"
    existing = sys.modules.get("fact_extractor")
    if (existing is not None and getattr(existing, "__file__", None)
            and Path(existing.__file__).resolve() == fe_path.resolve()):
        fe = existing
    else:
        fe = load_module(str(fe_path), "fact_extractor")

    head = fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
    expected = hashlib.sha256(
        (head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True)).encode("utf-8")
    ).hexdigest()[:12]
    unsorted = hashlib.sha256(
        (head + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA])).encode("utf-8")
    ).hexdigest()[:12]

    version = conversation_pipeline.prompt_version()
    assert version == expected
    assert version != unsorted