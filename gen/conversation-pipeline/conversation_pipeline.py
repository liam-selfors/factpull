"""Conversation pipeline: read, chunk, extract and model conversation sources."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) \
            and os.path.realpath(existing.__file__) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def is_conversation_source(source):
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root="."):
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(kind, source, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(
            source.path, source.source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(
            source.path, source.source_id, repo_root=repo_root)]
    return list(_load("chat-reader", repo_root).read_slack_export(
        source.path, source.source_id, repo_root=repo_root))


def build_conversations(sources, *, model, cache_dir=None, max_chars=6000, min_confidence=0.5,
                        reserved=(), call=None, passes=1, ledger_dir=None, now=None, repo_root="."):
    chunker = _load("conv-chunker", repo_root)
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)

    all_conversations = []
    all_pairs = []
    rejections = []
    extractions = []
    skipped = []
    read_count = 0

    for source in conv_sources:
        kind = MEDIA_TYPES[source.media_type]
        try:
            conversations = _read(kind, source, repo_root)
        except Exception as error:
            skipped.append([source.source_id, str(error)])
            continue
        read_count += 1
        all_conversations.extend(conversations)

        chunked = chunker.chunk_conversations(conversations, max_chars=max_chars, repo_root=repo_root)
        chunks = chunked[1]
        spans = chunker.render(conversations)[1]

        if model is None:
            continue

        fx = _load("fact-extractor", repo_root)
        version = prompt_version(repo_root)
        for p in range(1, passes + 1):
            if p == 1:
                pass_cache = cache_dir
            else:
                pass_cache = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
            kwargs = {"model": model, "cache_dir": pass_cache, "min_confidence": min_confidence,
                      "repo_root": repo_root}
            if call is not None:
                kwargs["call"] = call
            result = fx.extract(chunks, **kwargs)
            kept = list(_get(result, "facts"))
            kept.extend(fx.link_supersedes(list(kept), **kwargs))
            pairs = []
            for fact in kept:
                start = _get(_get(_get(fact, "evidence"), "location"), "start")
                pairs.append((fact, chunker.message_at(spans, start)))
            if p == 1:
                all_pairs.extend(pairs)
                rejections.extend(_get(result, "rejected"))
            extractions.append({
                "source_id": source.source_id,
                "pass_no": p,
                "prompt_version": version,
                "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs],
            })

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved.extend(lp.LEDGER_TABLES)
    modeled = modeler.model_conversations(all_conversations, all_pairs,
                                          reserved=model_reserved, repo_root=repo_root)
    conv_model = modeled[0]
    batches = list(modeled[1])

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        ledger_reserved = list(reserved) + [_get(et, "name") for et in _get(conv_model, "entity_types")]
        kwargs = {"ledger_dir": ledger_dir, "model_name": model, "now": now,
                  "reserved": ledger_reserved, "match_model": model, "cache_dir": cache_dir,
                  "repo_root": repo_root}
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, current, **kwargs)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches.extend(_get(ledger, "batches"))

    by_reason = {}
    for rejection in rejections:
        reason = _get(rejection, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_conversations),
        messages=sum(len(_get(c, "messages")) for c in all_conversations),
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
    )
