"""Conversation pipeline: reads, chunks, extracts and models every conversation source of a build."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat",
               "application/pdf": "document", "text/html": "document",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
               "audio/wav": "audio", "audio/mpeg": "audio", "audio/mp4": "audio", "audio/flac": "audio",
               "audio/ogg": "audio", "audio/webm": "audio"}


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


def _tool_root():
    directory = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(directory) != "gen":
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return os.path.dirname(directory)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(value, name):
    if isinstance(value, dict):
        return value[name]
    return getattr(value, name)


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    extractor = _load("fact-extractor", repo_root)
    text = (extractor.SYSTEM_PROMPT + "\n" + extractor.LINK_PROMPT + "\n"
            + json.dumps([extractor.SCHEMA, extractor.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(source, kind, cache_dir, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(source.path, source.source_id))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(source.path, source.source_id)]
    if kind == "chat":
        return list(_load("chat-reader", repo_root).read_slack_export(source.path, source.source_id))
    if kind == "document":
        return [_load("document-reader", repo_root).read_document(source.path, source.source_id)]
    return [_load("audio-reader", repo_root).read_audio(source.path, source.source_id, cache_dir=cache_dir)]


def _batch_dicts(batches, entity):
    for batch in batches:
        if _get(batch, "entity") == entity:
            columns = _get(batch, "columns")
            return [dict(zip(columns, row)) for row in _get(batch, "rows")]


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)), key=lambda s: s.source_id)
    all_conversations = []
    all_pairs = []
    extractions = []
    skipped = []
    source_count = 0
    message_count = 0
    fact_count = 0
    rejected_count = 0
    reasons = {}

    for source in conv_sources:
        source_id = source.source_id
        try:
            conversations = _read(source, MEDIA_TYPES[source.media_type], cache_dir, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        source_count += 1
        all_conversations.extend(conversations)
        for conversation in conversations:
            message_count += len(_get(conversation, "messages"))

        chunker = _load("conv-chunker", repo_root)
        chunks = chunker.chunk_conversations(conversations, max_chars=max_chars)[1]
        spans = chunker.render(conversations)[1]

        if model is not None:
            extractor = _load("fact-extractor", repo_root)
            for p in range(1, passes + 1):
                pass_cache = cache_dir
                if p > 1 and cache_dir is not None:
                    pass_cache = os.path.join(cache_dir, f"pass-{p}")
                kwargs = {"model": model, "cache_dir": pass_cache, "min_confidence": min_confidence}
                if call is not None:
                    kwargs["call"] = call
                result = extractor.extract(chunks, **kwargs)
                kept = list(_get(result, "facts"))
                kept.extend(extractor.link_supersedes(kept, **kwargs))
                pairs = [
                    (fact, chunker.message_at(spans, _get(_get(_get(fact, "evidence"), "location"), "start")))
                    for fact in kept
                ]
                if p == 1:
                    all_pairs.extend(pairs)
                    fact_count += len(kept)
                    for rejection in _get(result, "rejected"):
                        rejected_count += 1
                        reason = _get(rejection, "reason")
                        reasons[reason] = reasons.get(reason, 0) + 1
                extractions.append({
                    "source_id": source_id,
                    "pass_no": p,
                    "prompt_version": prompt_version(repo_root),
                    "facts": [[dataclasses.asdict(fact), message_id] for fact, message_id in pairs],
                })

    ledger_pipeline = None
    model_reserved = reserved
    if ledger_dir is not None:
        ledger_pipeline = _load("ledger-pipeline", repo_root)
        model_reserved = list(reserved) + list(ledger_pipeline.LEDGER_TABLES)

    modeled = _load("conv-modeler", repo_root).model_conversations(
        all_conversations, all_pairs, reserved=model_reserved)
    conv_model = modeled[0]
    batches = list(modeled[1])

    ledger = None
    if ledger_dir is not None:
        kwargs = {
            "ledger_dir": ledger_dir,
            "model_name": model,
            "now": now,
            "reserved": list(reserved) + [_get(et, "name") for et in _get(conv_model, "entity_types")],
            "match_model": model,
            "cache_dir": cache_dir,
            "participants": _batch_dicts(batches, "participant"),
            "entities": _batch_dicts(batches, "entity"),
            "tables": tables,
        }
        if call is not None:
            kwargs["call"] = call
        current = {s.source_id: s.content_hash for s in conv_sources}
        ledger = ledger_pipeline.record_and_detect(extractions, current, **kwargs)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches.extend(_get(ledger, "batches"))

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=source_count,
        conversations=len(all_conversations),
        messages=message_count,
        facts=fact_count,
        rejected=rejected_count,
        rejected_by_reason={reason: reasons[reason] for reason in sorted(reasons)},
        skipped=skipped,
        ledger=ledger,
    )
