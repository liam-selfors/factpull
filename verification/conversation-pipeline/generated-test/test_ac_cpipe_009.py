# hotdocs-criterion: sha256:255a5e3935d9df163d74e493f64b898c11e63830dc3eb71ff37e1320c50a0c84
import functools
import importlib.util
import inspect
import json
import mailbox
import re
import shutil
import sys
import types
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


def _dep_file(gen_dir, slug):
    module_name = slug.replace("-", "_")
    base = Path(gen_dir) / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def find_gen():
    starts = [Path(conversation_pipeline.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and _dep_file(p, "email-reader") is not None:
                return p
            cand = p / "gen"
            if cand.is_dir() and _dep_file(cand, "email-reader") is not None:
                return cand
    raise AssertionError("no gen directory holding email-reader found")


def load_dep(gen_dir, slug):
    module_name = slug.replace("-", "_")
    path = _dep_file(gen_dir, slug)
    assert path is not None, "dependency not found: " + slug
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


def write_cache(dir_path, key):
    target = Path(dir_path) / key[:2]
    target.mkdir(parents=True, exist_ok=True)
    (target / (key + ".json")).write_text(
        json.dumps({"model": "m", "response": {"facts": []}}), encoding="utf-8"
    )


def edit_one_message(mbox_path):
    box = mailbox.mbox(str(mbox_path))
    box.lock()
    try:
        for key in box.keys():
            msg = box[key]
            if msg.is_multipart():
                continue
            if msg.get_content_type() != "text/plain":
                continue
            cte = str(msg.get("Content-Transfer-Encoding", "")).strip().lower()
            if cte not in ("", "7bit", "8bit"):
                continue
            payload = msg.get_payload()
            if not isinstance(payload, str) or not payload.strip():
                continue
            msg.set_payload("Edited for the test.\n" + payload)
            box[key] = msg
            box.flush()
            return
    finally:
        box.unlock()
        box.close()
    raise AssertionError("no plain-text message found to edit")


def test_ac_cpipe_009(tmp_path):
    gen = find_gen()
    tool_root = str(gen.parent)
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
        content_hash=None,
    )
    d = tmp_path / "cache"
    d.mkdir()

    prompts = []

    def recording_call(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        prompts.append(system + "\n" + user)
        return {"facts": []}

    conversations = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=tool_root)
    _text, k1 = conv_chunker.chunk_conversations(conversations, layout=1, repo_root=tool_root)
    written = 0
    for chunk in k1:
        text = field(chunk, "text")
        if not text.strip():
            continue
        key = llm_client.cache_key(
            "m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk), fact_extractor.SCHEMA
        )
        write_cache(d, key)
        write_cache(d / "pass-2", key)
        written += 1
    assert written > 0

    def raising_runner(*args, **kwargs):
        raise AssertionError("model runner called")

    real_call = llm_client.call
    try:
        params = inspect.signature(real_call).parameters
    except (TypeError, ValueError):
        params = {}
    if "runner" in params:
        real_call = functools.partial(real_call, runner=raising_runner)

    def guarded_call(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        key = llm_client.cache_key(model, system, user, schema)
        if cache_dir is None or not (Path(cache_dir) / key[:2] / (key + ".json")).is_file():
            raise AssertionError("model call without a cached reply")
        return real_call(system, user, schema, model=model, cache_dir=cache_dir, **kwargs)

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2, call=guarded_call, repo_root=tool_root
    )
    assert field(result, "sources") == 1

    edit_one_message(copy)
    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2, call=recording_call, repo_root=tool_root
    )
    assert prompts, "the edited source made no model call"
    assert any("Edited for the test." in p for p in prompts)
    pattern = re.compile(r"message [0-9]+")
    for p in prompts:
        m = pattern.search(p)
        assert m is None, "prompt holds a counted location: " + repr(m.group(0) if m else "")