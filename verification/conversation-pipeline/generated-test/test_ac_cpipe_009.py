# hotdocs-criterion: sha256:3f3e268cda658568dd24211eb85b35d426683a0508ab2e31af872fb8145c9513
"""AC-CPIPE-009 (R-CPIPE-005): a source whose layout-1 chunks are cached for
every pass is chunked with layout 1 and makes no model call; once edited it is
chunked with layout 2, so no prompt carries a counted "message <n>" location."""

import functools
import importlib.util
import inspect
import json
import os
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import conversation_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_path(base, name):
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    pkg = base / name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def dep(slug):
    name = slug.replace("-", "_")
    here = Path(conversation_pipeline.__file__).resolve()
    bases = []
    for p in here.parents:
        if p.name == "gen":
            bases.append(p / slug)
    for p in here.parents:
        bases.append(p / "gen" / slug)
    bases.append(Path.cwd() / "gen" / slug)
    for p in Path(__file__).resolve().parents:
        bases.append(p / "gen" / slug)
    path = None
    for base in bases:
        path = _module_path(base, name)
        if path is not None:
            break
    if path is None:
        raise AssertionError("dependency " + slug + " not found")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), name)


def find_mbox():
    rel = Path("examples") / "conversations" / "enron-brazil.mbox"
    for p in Path(__file__).resolve().parents:
        candidate = p / rel
        if candidate.is_file():
            return candidate
    raise AssertionError("examples/conversations/enron-brazil.mbox not found above the test file")


def message_texts(email_reader, path, repo_root):
    convs = email_reader.read_email(str(path), "sources/e.mbox", repo_root=repo_root)
    return [field(m, "text") for c in convs for m in field(c, "messages")]


def edit_one_message(email_reader, path, repo_root):
    original_bytes = path.read_bytes()
    original_texts = message_texts(email_reader, path, repo_root)
    starts = [0] if original_bytes.startswith(b"From ") else []
    starts += [m.start() + 1 for m in re.finditer(rb"\nFrom ", original_bytes)]
    for start in starts:
        candidates = []
        for sep in (b"\r\n\r\n", b"\n\n"):
            i = original_bytes.find(sep, start)
            if i != -1:
                candidates.append((i, sep))
        if not candidates:
            continue
        i, sep = min(candidates)
        nl = b"\r\n" if sep == b"\r\n\r\n" else b"\n"
        at = i + len(sep)
        edited = original_bytes[:at] + b"Edited for this acceptance test." + nl + original_bytes[at:]
        path.write_bytes(edited)
        try:
            texts = message_texts(email_reader, path, repo_root)
        except Exception:
            texts = None
        if texts is not None and len(texts) == len(original_texts) and texts != original_texts:
            return
        path.write_bytes(original_bytes)
    raise AssertionError("could not change one message's text in the mbox copy")


def test_ac_cpipe_009(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    mbox = workspace / "sources" / "e.mbox"
    shutil.copyfile(str(find_mbox()), str(mbox))
    repo_root = str(workspace)

    email_reader = dep("email-reader")
    conv_chunker = dep("conv-chunker")
    fact_extractor = dep("fact-extractor")
    llm_client = dep("llm-client")

    source = SimpleNamespace(source_id="sources/e.mbox", path=str(mbox.resolve()),
                             media_type="application/mbox", content_hash="0" * 64, meta={},
                             kind="text")
    d = str(tmp_path / "cache")
    os.makedirs(d, exist_ok=True)

    log_path = tmp_path / "prompts.log"

    def recording_stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"system": system, "user": user}) + "\n")
        return {"facts": []}

    # Write the layout-1 cache files for both passes.
    convs = email_reader.read_email(str(mbox), "sources/e.mbox", repo_root=repo_root)
    _text, k1 = conv_chunker.chunk_conversations(convs, layout=1, repo_root=repo_root)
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
        raise AssertionError("a model call was made")

    try:
        params = inspect.signature(llm_client.call).parameters
    except (TypeError, ValueError):
        params = {}
    if "runner" in params:
        guarded_call = functools.partial(llm_client.call, runner=raising_runner)
    else:
        def guarded_call(system, user, schema, *, model=None, cache_dir=None, **kwargs):
            k = llm_client.cache_key(model, system, user, schema)
            target = os.path.join(cache_dir, k[:2], k + ".json") if cache_dir else None
            if target is None or not os.path.isfile(target):
                raising_runner()
            with open(target, encoding="utf-8") as fh:
                return json.load(fh)["response"]

    # First build: every pass's layout-1 chunks are cached, so no call is made.
    conversation_pipeline.build_conversations([source], model="m", cache_dir=d, passes=2,
                                              call=guarded_call, repo_root=repo_root)

    # Edit one message, then build again with the recording stub.
    edit_one_message(email_reader, mbox, repo_root)
    conversation_pipeline.build_conversations([source], model="m", cache_dir=d, passes=2,
                                              call=recording_stub, repo_root=repo_root)

    assert log_path.is_file(), "the stub received no prompt after the edit"
    entries = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert entries
    pattern = re.compile(r"message [0-9]+")
    for entry in entries:
        assert not pattern.search(entry["user"]), entry["user"][:500]
        assert not pattern.search(entry["system"]), entry["system"][:500]