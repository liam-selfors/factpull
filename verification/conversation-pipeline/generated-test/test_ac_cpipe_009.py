# hotdocs-criterion: sha256:37ba99164a9a383aee36177e2a27b10e5bef66a1d0a5b60bce3d92f1d761c196
import functools
import importlib.util
import inspect
import json
import mailbox
import os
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


def find_gen():
    module_file = Path(conversation_pipeline.__file__).resolve()
    for p in module_file.parents:
        if p.name == "gen":
            return p
    for p in module_file.parents:
        if (p / "gen").is_dir():
            return p / "gen"
    for p in [Path.cwd()] + list(Path.cwd().parents):
        if (p / "gen").is_dir():
            return p / "gen"
    raise AssertionError("no gen directory found for the tool root")


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def find_mbox():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("enron-brazil.mbox not found above the test file")


def raising_runner(*args, **kwargs):
    raise AssertionError("model runner was called")


def call_with_raising_runner(llm_client):
    params = inspect.signature(llm_client.call).parameters
    name = None
    if "runner" in params:
        name = "runner"
    else:
        for p in params:
            if "run" in p.lower():
                name = p
                break
    assert name is not None, "llm-client call takes no runner parameter"
    return functools.partial(llm_client.call, **{name: raising_runner})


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
            cte = (msg.get("Content-Transfer-Encoding") or "").strip().lower()
            if cte not in ("", "7bit", "8bit"):
                continue
            payload = msg.get_payload()
            if not isinstance(payload, str) or not payload.strip():
                continue
            msg.set_payload("Edited for the layout test today.\n\n" + payload)
            box[key] = msg
            box.flush()
            return
    finally:
        box.unlock()
        box.close()
    raise AssertionError("no plain-text message to edit")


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
    shutil.copyfile(str(find_mbox()), str(copy))

    source = types.SimpleNamespace(
        source_id="sources/e.mbox",
        path=str(copy),
        media_type="application/mbox",
        content_hash="0" * 64,
    )
    d = tmp_path / "cache"
    d.mkdir()

    prompts = []

    def recording_call(system, user, schema, *, model, cache_dir=None, **kwargs):
        prompts.append(system)
        prompts.append(user)
        return {"facts": []}

    conversations = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=tool_root)
    _, k1 = conv_chunker.chunk_conversations(conversations, layout=1, repo_root=tool_root)
    written = 0
    for chunk in k1:
        text = field(chunk, "text")
        if not text.strip():
            continue
        k = llm_client.cache_key("m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk),
                                 fact_extractor.SCHEMA)
        for directory in (d, d / "pass-2"):
            target = directory / k[:2] / (k + ".json")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps({"model": "m", "response": {"facts": []}}), encoding="utf-8")
        written += 1
    assert written > 0

    # Every pass's layout-1 chunks are cached: layout 1, no model call.
    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2,
        call=call_with_raising_runner(llm_client), repo_root=tool_root)

    edit_one_message(copy)
    edited = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=tool_root)
    before_texts = [m.text for c in conversations for m in c.messages]
    after_texts = [m.text for c in edited for m in c.messages]
    assert before_texts != after_texts

    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2,
        call=recording_call, repo_root=tool_root)

    assert prompts, "the edited source made no model call"
    for prompt in prompts:
        assert re.search(r"message [0-9]+", prompt) is None, prompt