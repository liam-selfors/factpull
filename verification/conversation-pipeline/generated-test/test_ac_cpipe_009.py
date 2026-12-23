# hotdocs-criterion: sha256:0682647fb28f064fcb2781aca5dd6a1f9d128547041969becc2d7b94f2bb1580
import functools
import hashlib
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


def _gen_dir():
    return next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


def _find_mbox():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("examples/conversations/enron-brazil.mbox not found above the test file")


def _raising_runner(*args, **kwargs):
    raise AssertionError("a model call was made")


def _make_raising_call(llm, cache_key):
    params = inspect.signature(llm.call).parameters
    runner_name = next((n for n in params if "runner" in n), None)
    if runner_name is not None:
        return functools.partial(llm.call, **{runner_name: _raising_runner})

    # Fallback: answer only from the cache, else behave as the raising runner.
    def call(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        k = cache_key(model, system, user, schema)
        path = os.path.join(cache_dir, k[:2], k + ".json") if cache_dir else None
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)["response"]
        _raising_runner()

    return call


def _texts(convs):
    return [m.text for c in convs for m in c.messages]


def test_ac_cpipe_009(tmp_path):
    gen = _gen_dir()
    repo_root = str(gen.parent)
    email_reader = _load_dep("email-reader")
    conv_chunker = _load_dep("conv-chunker")
    fact_extractor = _load_dep("fact-extractor")
    llm_client = _load_dep("llm-client")

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    copy = workspace / "sources" / "e.mbox"
    shutil.copyfile(str(_find_mbox()), str(copy))
    source_id = "sources/e.mbox"

    def make_source():
        data = copy.read_bytes()
        return types.SimpleNamespace(
            source_id=source_id,
            kind="text",
            path=str(copy),
            media_type="application/mbox",
            content_hash=hashlib.sha256(data).hexdigest(),
            meta={},
        )

    d = tmp_path / "cache"
    d.mkdir()

    prompts = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        prompts.append(system)
        prompts.append(user)
        return {"facts": []}

    # Write the layout-1 cache for both passes directly.
    convs = email_reader.read_email(str(copy), source_id, repo_root=repo_root)
    _, k1 = conv_chunker.chunk_conversations(convs, layout=1, repo_root=repo_root)
    written = 0
    for chunk in k1:
        if not chunk.text.strip():
            continue
        k = llm_client.cache_key(
            "m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk), fact_extractor.SCHEMA
        )
        for directory in (d, d / "pass-2"):
            target = directory / k[:2]
            target.mkdir(parents=True, exist_ok=True)
            (target / (k + ".json")).write_text(
                json.dumps({"model": "m", "response": {"facts": []}}), encoding="utf-8"
            )
        written += 1
    assert written > 0

    raising_call = _make_raising_call(llm_client, llm_client.cache_key)

    result = conversation_pipeline.build_conversations(
        [make_source()], model="m", cache_dir=str(d), passes=2, call=raising_call, repo_root=repo_root
    )
    assert result is not None
    assert field(result, "sources") == 1

    # Change one message's text in the mbox.
    raw = copy.read_bytes()
    before_texts = _texts(convs)
    edited = False
    for text in before_texts:
        for line in text.split("\n"):
            line = line.strip()
            if len(line) < 12 or "=" in line:
                continue
            encoded = line.encode("utf-8")
            if raw.count(encoded) == 1:
                copy.write_bytes(raw.replace(encoded, encoded + b" zebra quokka", 1))
                after_texts = _texts(email_reader.read_email(str(copy), source_id, repo_root=repo_root))
                if after_texts != before_texts:
                    edited = True
                    break
                copy.write_bytes(raw)
        if edited:
            break
    assert edited, "could not change one message's text in the mbox"

    conversation_pipeline.build_conversations(
        [make_source()], model="m", cache_dir=str(d), passes=2, call=stub, repo_root=repo_root
    )

    assert prompts, "the edited source made no model call"
    for prompt in prompts:
        assert re.search(r"message [0-9]+", prompt) is None, prompt