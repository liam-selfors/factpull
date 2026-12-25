# hotdocs-criterion: sha256:d876fea6d00d6a6de9cbf5d010c16ddf77e2cb754c6e6351605bc516694aa044
import functools
import importlib.util
import inspect
import json
import os
import re
import shutil
import sys
import types
from pathlib import Path

import conversation_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep_path(root, slug):
    name = slug.replace("-", "_")
    base = Path(root) / "gen" / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    pkg = base / name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_roots():
    roots = []
    try:
        here = Path(conversation_pipeline.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p.parent)
        roots.extend(here.parents)
    except Exception:
        pass
    roots.append(Path(os.getcwd()).resolve())
    roots.extend(Path(os.getcwd()).resolve().parents)
    roots.extend(Path(__file__).resolve().parents)
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def find_root(slug):
    for root in _candidate_roots():
        if _dep_path(root, slug) is not None:
            return root
    raise AssertionError("dependency not found: " + slug)


def load_dep(slug):
    name = slug.replace("-", "_")
    path = _dep_path(find_root(slug), slug)
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), name)


def find_mbox():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("enron-brazil.mbox not found above the test file")


def clean_surrogates(conversations):
    def fix(obj):
        for key, value in list(vars(obj).items()):
            if isinstance(value, str):
                new = "".join("\ufffd" if "\ud800" <= ch <= "\udfff" else ch for ch in value)
                if new != value:
                    setattr(obj, key, new)

    for conv in conversations:
        fix(conv)
        for m in conv.messages:
            fix(m)
        for p in conv.participants:
            fix(p)


def raising_runner(*args, **kwargs):
    raise AssertionError("model was called")


def make_raising_call(llm_client):
    real = llm_client.call
    try:
        params = inspect.signature(real).parameters
    except (TypeError, ValueError):
        params = {}
    if "runner" in params:
        return functools.partial(real, runner=raising_runner)

    def call(system, user, schema, *, model, cache_dir=None, **kwargs):
        if cache_dir is not None:
            k = llm_client.cache_key(model, system, user, schema)
            path = os.path.join(cache_dir, k[:2], k + ".json")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    return json.load(fh)["response"]
        raise AssertionError("model was called")

    return call


def test_ac_cpipe_009(tmp_path):
    email_reader = load_dep("email-reader")
    conv_chunker = load_dep("conv-chunker")
    fact_extractor = load_dep("fact-extractor")
    llm_client = load_dep("llm-client")
    dep_root = str(find_root("email-reader"))

    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    copy = sources_dir / "e.mbox"
    shutil.copyfile(str(find_mbox()), str(copy))
    source = types.SimpleNamespace(
        source_id="sources/e.mbox",
        path=str(copy),
        media_type="application/mbox",
        content_hash="0" * 64,
        kind="text",
        meta={},
    )
    d = tmp_path / "cache"
    d.mkdir()

    prompts = []

    def recording_call(system, user, schema, **kwargs):
        prompts.append(system)
        prompts.append(user)
        return {"facts": []}

    conversations = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=dep_root)
    clean_surrogates(conversations)
    _text, k1 = conv_chunker.chunk_conversations(conversations, layout=1, repo_root=dep_root)
    assert k1, "expected layout-1 chunks"

    payload = json.dumps({"model": "m", "response": {"facts": []}})
    for directory in (str(d), os.path.join(str(d), "pass-2")):
        for chunk in k1:
            if not chunk.text.strip():
                continue
            k = llm_client.cache_key("m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk),
                                     fact_extractor.SCHEMA)
            target = os.path.join(directory, k[:2], k + ".json")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(payload)

    raising_call = make_raising_call(llm_client)
    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2, call=raising_call)
    assert result is not None
    assert field(result, "sources") == 1

    # Edit one message's text in the mbox.
    raw = copy.read_bytes().decode("latin-1")
    target_line = None
    for conv in conversations:
        for m in conv.messages:
            for line in (m.text or "").split("\n"):
                s = line.strip()
                if len(s) >= 20 and not s.startswith("From") and s in raw:
                    target_line = s
                    break
            if target_line:
                break
        if target_line:
            break
    assert target_line is not None, "no editable message line found"
    edited = raw.replace(target_line, target_line + " EDITED BY TEST", 1)
    assert edited != raw
    copy.write_bytes(edited.encode("latin-1"))

    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2, call=recording_call)

    assert prompts, "the recording stub received no prompt"
    pattern = re.compile(r"message [0-9]+")
    for prompt in prompts:
        found = pattern.search(prompt)
        assert found is None, "prompt contains a counted message location: " + repr(
            found.group(0) if found else None)