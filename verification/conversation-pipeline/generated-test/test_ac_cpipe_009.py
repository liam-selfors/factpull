# hotdocs-criterion: sha256:2c1f3bee965cdaeaa814eb2ed8298dfa65ed21c7fc3aa75b6167df63757f2473
import email
import email.policy
import functools
import hashlib
import importlib.util
import inspect
import json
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


def tool_root():
    for p in Path(conversation_pipeline.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    return Path.cwd()


def load_dep(slug):
    root = tool_root()
    module_name = slug.replace("-", "_")
    candidates = []
    for base_root in (Path.cwd(), root):
        base = base_root / "gen" / slug
        if base.is_dir():
            candidates.append(base)
            break
    if not candidates:
        candidates.append(root / "gen" / slug)
    base = candidates[0]
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def find_mbox():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for parent in Path(__file__).resolve().parents:
        candidate = parent / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("examples/conversations/enron-brazil.mbox not found above the test file")


def make_source(path):
    data = Path(path).read_bytes()
    return types.SimpleNamespace(
        source_id="sources/e.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )


def edit_one_message(path):
    data = Path(path).read_bytes()
    lines = data.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith(b"From ")]
    assert starts, "the mbox holds no message"
    bounds = list(zip(starts, starts[1:] + [len(lines)]))
    for start, end in bounds:
        block = lines[start:end]
        msg = email.message_from_bytes(b"".join(block[1:]), policy=email.policy.default)
        if msg.is_multipart():
            continue
        if msg.get_content_type() != "text/plain":
            continue
        cte = str(msg.get("Content-Transfer-Encoding", "") or "").strip().lower()
        if cte == "base64":
            continue
        blank = None
        for j in range(1, len(block)):
            if block[j].strip() == b"":
                blank = j
                break
        if blank is None:
            continue
        ending = b"\r\n" if block[blank].endswith(b"\r\n") else b"\n"
        insert_at = start + blank + 1
        new_lines = lines[:insert_at] + [b"Edited by the test: the plan changed today." + ending] + lines[insert_at:]
        Path(path).write_bytes(b"".join(new_lines))
        return
    raise AssertionError("no plain-text message to edit in the mbox")


def test_ac_cpipe_009(tmp_path):
    root = str(tool_root())
    email_reader = load_dep("email-reader")
    conv_chunker = load_dep("conv-chunker")
    fact_extractor = load_dep("fact-extractor")
    llm_client = load_dep("llm-client")

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    copy = workspace / "sources" / "e.mbox"
    shutil.copyfile(str(find_mbox()), str(copy))
    d = tmp_path / "cache"
    d.mkdir()

    prompts = []

    def stub(*args, **kwargs):
        values = list(args) + [kwargs.get(n) for n in ("system", "user", "system_prompt", "user_prompt", "prompt")]
        for value in values:
            if isinstance(value, str):
                prompts.append(value)
        return {"facts": []}

    conversations = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=root)
    _text, k1 = conv_chunker.chunk_conversations(conversations, layout=1, repo_root=root)
    assert k1, "layout-1 chunking gave no chunks"
    written = 0
    for chunk in k1:
        if not field(chunk, "text").strip():
            continue
        k = llm_client.cache_key("m", fact_extractor.SYSTEM_PROMPT, fact_extractor.user_prompt(chunk),
                                 fact_extractor.SCHEMA)
        for directory in (d, d / "pass-2"):
            target = directory / k[:2]
            target.mkdir(parents=True, exist_ok=True)
            (target / (k + ".json")).write_text(
                json.dumps({"model": "m", "response": {"facts": []}}), encoding="utf-8")
        written += 1
    assert written > 0

    def raising_runner(*args, **kwargs):
        raise AssertionError("model call made")

    params = inspect.signature(llm_client.call).parameters
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    assert "runner" in params or accepts_kwargs, "llm-client call takes no runner"
    no_call = functools.partial(llm_client.call, runner=raising_runner)

    source = make_source(copy)
    result = conversation_pipeline.build_conversations(
        [source], model="m", cache_dir=str(d), passes=2, call=no_call, repo_root=root)
    assert result is not None

    before_texts = [m.text for c in conversations for m in c.messages]
    edit_one_message(copy)
    after = email_reader.read_email(str(copy), "sources/e.mbox", repo_root=root)
    after_texts = [m.text for c in after for m in c.messages]
    assert before_texts != after_texts, "the edit did not change any message's text"

    source2 = make_source(copy)
    conversation_pipeline.build_conversations(
        [source2], model="m", cache_dir=str(d), passes=2, call=stub, repo_root=root)

    assert prompts, "the recording stub received no prompt"
    pattern = re.compile(r"message [0-9]+")
    for prompt in prompts:
        match = pattern.search(prompt)
        assert match is None, "prompt holds " + repr(match.group(0) if match else None)