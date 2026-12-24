"""Conversation pipeline: read, clean, chunk, extract and model conversation sources."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import sys

MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat",
               "application/pdf": "document", "text/html": "document",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
               "audio/wav": "audio", "audio/mpeg": "audio", "audio/mp4": "audio", "audio/flac": "audio",
               "audio/ogg": "audio", "audio/webm": "audio"}

_SURROGATES = re.compile("[\ud800-\udfff]")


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
    replaced: list = dataclasses.field(default_factory=list)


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
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def is_conversation_source(source) -> bool:
    return _get(source, "media_type") in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _clean(obj):
    names = getattr(obj, "__dataclass_fields__", None) or vars(obj)
    total = 0
    for name in list(names):
        value = getattr(obj, name)
        if isinstance(value, str):
            new, n = _SURROGATES.subn("\ufffd", value)
            if n:
                object.__setattr__(obj, name, new)
                total += n
    return total


def _clean_source(conversations):
    total = 0
    location = None
    found = False
    for conv in conversations:
        total += _clean(conv)
        for participant in conv.participants:
            total += _clean(participant)
        for message in conv.messages:
            n = _clean(message)
            total += n
            if n and not found:
                found = True
                location = message.location
    return total, location


def _read(kind, path, source_id, cache_dir, repo_root):
    if kind == "email":
        return _load("email-reader", repo_root).read_email(path, source_id, repo_root=repo_root)
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, source_id, repo_root=repo_root)]
    if kind == "chat":
        return _load("chat-reader", repo_root).read_slack_export(path, source_id, repo_root=repo_root)
    if kind == "document":
        return [_load("document-reader", repo_root).read_document(path, source_id, repo_root=repo_root)]
    return [_load("audio-reader", repo_root).read_audio(path, source_id, cache_dir=cache_dir,
                                                         repo_root=repo_root)]


def _pass_dir(cache_dir, p):
    if p == 1 or cache_dir is None:
        return cache_dir
    return os.path.join(cache_dir, f"pass-{p}")


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: _get(s, "source_id"))
    kw = {} if call is None else {"call": call}

    all_convs = []
    all_pairs = []
    rejections = []
    skipped = []
    replaced = []
    extractions = []
    n_sources = 0
    n_messages = 0
    pv = None

    for source in conv_sources:
        source_id = _get(source, "source_id")
        kind = MEDIA_TYPES[_get(source, "media_type")]
        try:
            convs = list(_read(kind, _get(source, "path"), source_id, cache_dir, repo_root))
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue

        count, location = _clean_source(convs)
        if count:
            replaced.append([source_id, count, location])

        n_sources += 1
        n_messages += sum(len(c.messages) for c in convs)
        all_convs.extend(convs)

        chunker = _load("conv-chunker", repo_root)
        layout = 2
        if model is not None and cache_dir is not None:
            fx = _load("fact-extractor", repo_root)
            _, k1 = chunker.chunk_conversations(convs, max_chars=max_chars, layout=1, repo_root=repo_root)
            if all(fx.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        _, chunks = chunker.chunk_conversations(convs, max_chars=max_chars, layout=layout,
                                                repo_root=repo_root)
        _, spans = chunker.render(convs, layout=layout)

        if model is None:
            continue
        fx = _load("fact-extractor", repo_root)
        if pv is None:
            pv = prompt_version(repo_root)
        for p in range(1, passes + 1):
            pdir = _pass_dir(cache_dir, p)
            result = fx.extract(chunks, model=model, cache_dir=pdir, min_confidence=min_confidence,
                                repo_root=repo_root, **kw)
            kept = list(_get(result, "facts"))
            kept += list(fx.link_supersedes(kept, model=model, cache_dir=pdir,
                                            min_confidence=min_confidence, repo_root=repo_root, **kw))
            pairs = [(f, chunker.message_at(spans, _get(_get(_get(f, "evidence"), "location"), "start")))
                     for f in kept]
            if p == 1:
                all_pairs.extend(pairs)
                rejections.extend(_get(result, "rejected"))
            extractions.append({"source_id": source_id, "pass_no": p, "prompt_version": pv,
                                "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs]})

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved += list(lp.LEDGER_TABLES)
    conv_model, batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        current = {_get(s, "source_id"): _get(s, "content_hash") for s in conv_sources}

        def rows_of(entity):
            out = []
            for b in batches:
                if _get(b, "entity") == entity:
                    cols = list(_get(b, "columns"))
                    out.extend(dict(zip(cols, row)) for row in _get(b, "rows"))
            return out

        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]
        ledger = lp.record_and_detect(extractions, current, ledger_dir=ledger_dir, model_name=model,
                                      now=now, reserved=list(reserved) + type_names, match_model=model,
                                      cache_dir=cache_dir, participants=rows_of("participant"),
                                      entities=rows_of("entity"), tables=tables, repo_root=repo_root,
                                      **kw)
        lmodel = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(lmodel, "entity_types"))
        _get(conv_model, "relationships").extend(_get(lmodel, "relationships"))
        batches.extend(_get(ledger, "batches"))

    by_reason = {}
    for r in rejections:
        reason = _get(r, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(model=conv_model, batches=batches, sources=n_sources,
                     conversations=len(all_convs), messages=n_messages, facts=len(all_pairs),
                     rejected=len(rejections),
                     rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
                     skipped=skipped, ledger=ledger, replaced=replaced)
