"""Conversation pipeline: read, chunk, extract and model every conversation source of a build."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from collections import Counter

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
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(kind, path, source_id, cache_dir, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(path, source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, source_id, repo_root=repo_root)]
    if kind == "chat":
        return list(_load("chat-reader", repo_root).read_slack_export(path, source_id, repo_root=repo_root))
    if kind == "document":
        return [_load("document-reader", repo_root).read_document(path, source_id, repo_root=repo_root)]
    return [_load("audio-reader", repo_root).read_audio(path, source_id, cache_dir=cache_dir,
                                                         repo_root=repo_root)]


def _rows_as_dicts(batches, entity):
    out = []
    for batch in batches:
        if _get(batch, "entity") == entity:
            columns = list(_get(batch, "columns"))
            for row in _get(batch, "rows"):
                out.append(dict(zip(columns, row)))
    return out


def build_conversations(sources: list, *, model=None, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted([s for s in sources if is_conversation_source(s)], key=lambda s: s.source_id)
    chunker = _load("conv-chunker", repo_root)
    version = prompt_version(repo_root) if model is not None else None

    all_convs = []
    all_pairs = []
    rejections = []
    extractions = []
    skipped = []
    read_count = 0

    for source in conv_sources:
        source_id = source.source_id
        kind = MEDIA_TYPES[source.media_type]
        try:
            convs = _read(kind, source.path, source_id, cache_dir, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        read_count += 1
        all_convs.extend(convs)
        _text, chunks = chunker.chunk_conversations(convs, max_chars=max_chars, repo_root=repo_root)
        _rendered, spans = chunker.render(convs)
        if model is None:
            continue
        fx = _load("fact-extractor", repo_root)
        for p in range(1, passes + 1):
            if p == 1:
                pass_cache = cache_dir
            else:
                pass_cache = os.path.join(cache_dir, f"pass-{p}") if cache_dir is not None else None
            kwargs = {"model": model, "cache_dir": pass_cache, "min_confidence": min_confidence,
                      "repo_root": repo_root}
            if call is not None:
                kwargs["call"] = call
            result = fx.extract(chunks, **kwargs)
            kept = list(_get(result, "facts"))
            kept = kept + list(fx.link_supersedes(kept, **kwargs))
            pairs = [(fact, chunker.message_at(spans, _get(_get(_get(fact, "evidence"), "location"), "start")))
                     for fact in kept]
            if p == 1:
                all_pairs.extend(pairs)
                rejections.extend(_get(result, "rejected"))
            extractions.append({"source_id": source_id, "pass_no": p, "prompt_version": version,
                                "facts": [[dataclasses.asdict(fact), mid] for fact, mid in pairs]})

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)
    conv_model, batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]
        kwargs = {"ledger_dir": ledger_dir, "model_name": model, "now": now,
                  "reserved": list(reserved) + type_names, "match_model": model,
                  "cache_dir": cache_dir, "participants": _rows_as_dicts(batches, "participant"),
                  "entities": _rows_as_dicts(batches, "entity"), "tables": tables,
                  "repo_root": repo_root}
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, current, **kwargs)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches = batches + list(_get(ledger, "batches"))

    reasons = Counter(_get(r, "reason") for r in rejections)
    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=sum(len(_get(c, "messages")) for c in all_convs),
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: reasons[k] for k in sorted(reasons)},
        skipped=skipped,
        ledger=ledger,
    )
