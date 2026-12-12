"""Conversation pipeline: read, chunk, extract and model conversation sources."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from collections import Counter

MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat"}


@dataclasses.dataclass(eq=True)
class ConvBuild:
    model: object
    batches: list
    sources: int
    conversations: int
    messages: int
    facts: int
    rejected: int
    rejected_by_reason: dict
    skipped: list
    ledger: object


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(kind, path, source_id, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(path, source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, source_id, repo_root=repo_root)]
    return list(_load("chat-reader", repo_root).read_slack_export(path, source_id, repo_root=repo_root))


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)), key=lambda s: s.source_id)
    chunker = _load("conv-chunker", repo_root)
    call_kw = {} if call is None else {"call": call}

    all_convs = []
    all_pairs = []
    rejections = []
    skipped = []
    extractions = []
    read_count = 0
    message_count = 0
    version = prompt_version(repo_root) if model is not None else None

    for source in conv_sources:
        source_id = source.source_id
        kind = MEDIA_TYPES[source.media_type]
        try:
            convs = _read(kind, source.path, source_id, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        read_count += 1
        all_convs.extend(convs)
        for conv in convs:
            message_count += len(_get(conv, "messages"))

        _text, chunks = chunker.chunk_conversations(convs, max_chars=max_chars, repo_root=repo_root)
        spans = chunker.render(convs)[1]

        if model is not None:
            fx = _load("fact-extractor", repo_root)
            for p in range(1, passes + 1):
                if p == 1:
                    pass_cache = cache_dir
                else:
                    pass_cache = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
                result = fx.extract(chunks, model=model, cache_dir=pass_cache,
                                    min_confidence=min_confidence, repo_root=repo_root, **call_kw)
                kept = list(_get(result, "facts"))
                links = fx.link_supersedes(kept, model=model, cache_dir=pass_cache,
                                           min_confidence=min_confidence, repo_root=repo_root, **call_kw)
                kept = kept + list(links)
                pairs = []
                for fact in kept:
                    start = _get(_get(_get(fact, "evidence"), "location"), "start")
                    pairs.append((fact, chunker.message_at(spans, start)))
                if p == 1:
                    all_pairs.extend(pairs)
                    rejections.extend(_get(result, "rejected"))
                extractions.append({
                    "source_id": source_id,
                    "pass_no": p,
                    "prompt_version": version,
                    "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs],
                })

    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)

    modeler = _load("conv-modeler", repo_root)
    conv_model, batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        ledger_reserved = list(reserved) + [_get(et, "name") for et in _get(conv_model, "entity_types")]
        ledger = lp.record_and_detect(extractions, current, ledger_dir=ledger_dir, model_name=model,
                                      now=now, reserved=ledger_reserved, match_model=model,
                                      cache_dir=cache_dir, repo_root=repo_root, **call_kw)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches.extend(_get(ledger, "batches"))

    reasons = Counter(_get(r, "reason") for r in rejections)

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=message_count,
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: reasons[k] for k in sorted(reasons)},
        skipped=skipped,
        ledger=ledger,
    )
