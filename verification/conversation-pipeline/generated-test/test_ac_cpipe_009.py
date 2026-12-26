# hotdocs-criterion: sha256:ff1fe2f7670fb4f8ee98ae3f0d8bee0f26bbeb35627ce6ba95eae30f5b2810f6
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


def find_gen():
    for p in Path(conversation_pipeline.__file__).resolve().parents:
        if p.name == "gen":
            return p
    for start in (Path.cwd().resolve(), Path(__file__).resolve().parent):
        for p in [start] + list(start.parents):
            candidate = p / "gen"
            if candidate.is_dir():
                return candidate
    raise AssertionError("no gen directory found")


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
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


def find_example():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("examples/conversations/enron-brazil.mbox not found above the test file")


def raising_runner(*args, **kwargs):
    raise AssertionError("model runner was called")


def make_no_model_call(llm_client):
    params = inspect.signature(llm_client.call).parameters
    names = [n for n in params if "runner" in n]
    if not names:
        names = [n for n in params if n in ("run", "transport", "send", "client")]
    assert names, "llm-client call has no runner parameter"
    runner_name = names[0]

    def call(*args, **kwargs):
        kwargs[runner_name] = raising_runner
        return llm_client.call(*args, **kwargs)

    return call


def message_texts(email_reader, path, root):
    convs = email_reader.read_email(str(path), "sources/e.mbox", repo_root=root)
    return [m.text for c in convs for m in c.messages]


def test_ac_cpipe_009(tmp_path):
    gen = find_gen()
    root = str(gen.parent)
    email_reader = load_dep(gen, "email-reader")
    conv_chunker = load_dep(gen, "conv-chunker")
    fact_extractor = load_dep(gen, "fact-extractor")
    llm_client = load_dep(gen, "llm-client")

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    copy = workspace / "sources" / "e.mbox"
    shutil.copyfile(str(find_example()), str(copy))
    source = types.SimpleNamespace(
        source_id="sources/e.mbox",
        path=str(copy),
        media_type="application/mbox",
        content_hash="0" * 64,
        kind="text",
        meta={},
    )
    d = str(tmp_path / "cache")

    convs = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=root)
    _text, k1 = conv_chunker.chunk_conversations(convs, layout=1, repo_root=root)
    assert k1, "the example mbox gives no chunks"
    payload = json.dumps({"model": "m", "response": {"facts": []}})
    for chunk in k1:
        if not chunk.text.strip():
            continue
        k = llm_client.cache_key("m", fact_extractor.SYSTEM_PROMPT,
                                 fact_extractor.user_prompt(chunk), fact_extractor.SCHEMA)
        for directory in (d, os.path.join(d, "pass-2")):
            target = Path(directory) / k[:2] / (k + ".json")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload, encoding="utf-8")

    no_call = make_no_model_call(llm_client)
    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=d, passes=2, call=no_call, repo_root=root)
    assert result is not None

    # Change one message's text in the mbox.
    original = copy.read_bytes()
    before_texts = message_texts(email_reader, copy, root)
    candidates = []
    for text in before_texts:
        for line in text.split("\n"):
            line = line.strip()
            if len(line) >= 20 and not line.endswith("="):
                candidates.append(line)
    changed = False
    for line in candidates:
        try:
            needle = line.encode("ascii")
        except UnicodeEncodeError:
            continue
        idx = original.find(needle)
        if idx < 0:
            continue
        pos = idx + len(needle)
        edited = original[:pos] + b" zzq edited text" + original[pos:]
        copy.write_bytes(edited)
        try:
            after_texts = message_texts(email_reader, copy, root)
        except Exception:
            copy.write_bytes(original)
            continue
        if after_texts != before_texts:
            changed = True
            break
        copy.write_bytes(original)
    assert changed, "could not change one message's text in the mbox"

    prompts = []

    def recording(system, user, schema, *, model, cache_dir=None, **kwargs):
        prompts.append(system)
        prompts.append(user)
        return {"facts": []}

    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=d, passes=2, call=recording, repo_root=root)

    assert prompts, "the edited source made no model call"
    pattern = re.compile("message [0-9]+")
    for prompt in prompts:
        assert pattern.search(prompt) is None, prompt[:500]