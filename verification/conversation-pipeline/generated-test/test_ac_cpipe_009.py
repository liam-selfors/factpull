# hotdocs-criterion: sha256:d876fea6d00d6a6de9cbf5d010c16ddf77e2cb754c6e6351605bc516694aa044
import functools
import importlib.util
import inspect
import json
import mailbox
import os
import re
import shutil
import sys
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


def _gen_dir():
    return next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def find_example():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("examples/conversations/enron-brazil.mbox not found above the test file")


def message_texts(conversations):
    return [field(m, "text") for c in conversations for m in field(c, "messages")]


def edit_one_message(path):
    box = mailbox.mbox(str(path))
    box.lock()
    try:
        edited = False
        for key in list(box.keys()):
            msg = box[key]
            if msg.is_multipart():
                continue
            if msg.get_content_type() != "text/plain":
                continue
            cte = (msg.get("Content-Transfer-Encoding") or "").strip().lower()
            if cte in ("base64", "quoted-printable"):
                continue
            payload = msg.get_payload()
            if not isinstance(payload, str):
                continue
            msg.set_payload("Edited by the acceptance test today.\n" + payload)
            box[key] = msg
            edited = True
            break
        assert edited, "no plain-text message to edit in the mbox"
        box.flush()
    finally:
        box.unlock()
        box.close()


def test_ac_cpipe_009(tmp_path):
    tool_root = str(_gen_dir().parent)
    email_reader = load_dep("email-reader")
    conv_chunker = load_dep("conv-chunker")
    fact_extractor = load_dep("fact-extractor")
    llm_client = load_dep("llm-client")

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    copy = workspace / "sources" / "e.mbox"
    shutil.copyfile(str(find_example()), str(copy))
    source = SimpleNamespace(source_id="sources/e.mbox", path=str(copy),
                             media_type="application/mbox", content_hash="0" * 64, kind="text", meta={})
    d = str(tmp_path / "cache")
    os.makedirs(d)

    conversations = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=tool_root)
    text1, k1 = conv_chunker.chunk_conversations(conversations, layout=1, repo_root=tool_root)
    assert re.search("message [0-9]+", text1), "layout-1 text should carry the reader's message locations"

    written = 0
    for chunk in k1:
        if not field(chunk, "text").strip():
            continue
        k = llm_client.cache_key("m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk),
                                 fact_extractor.SCHEMA)
        for directory in (d, os.path.join(d, "pass-2")):
            target = os.path.join(directory, k[:2], k + ".json")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"model": "m", "response": {"facts": []}}))
        written += 1
    assert written > 0

    def raising_runner(*args, **kwargs):
        raise AssertionError("the model was called")

    if "runner" in inspect.signature(llm_client.call).parameters:
        no_call = functools.partial(llm_client.call, runner=raising_runner)
    else:
        def no_call(system, user, schema, *, model, cache_dir=None, **kwargs):
            k = llm_client.cache_key(model, system, user, schema)
            if cache_dir is not None:
                target = os.path.join(cache_dir, k[:2], k + ".json")
                if os.path.exists(target):
                    with open(target, encoding="utf-8") as fh:
                        return json.load(fh)["response"]
            raise AssertionError("the model was called")

    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=d, passes=2, call=no_call, repo_root=tool_root)
    assert field(result, "sources") == 1

    before = message_texts(conversations)
    edit_one_message(copy)
    after = message_texts(email_reader.read_email(str(copy), "sources/e.mbox", repo_root=tool_root))
    assert before != after, "the edit should change one message's text"

    prompts = []

    def stub(system, user, schema, *, model, cache_dir=None, **kwargs):
        prompts.append(user)
        return {"facts": []}

    conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=d, passes=2, call=stub, repo_root=tool_root)

    assert prompts, "the edited source should be sent to the model"
    for prompt in prompts:
        assert not re.search("message [0-9]+", prompt), prompt[:500]