"""Conversation pipeline: read, chunk, extract and model every conversation source."""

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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fe = _load("fact-extractor", repo_root)
    text = (fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
            + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True))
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


def _pass_dir(cache_dir, p):
    if p == 1 or cache_dir is None:
        return cache_dir
    return os.path.join(cache_dir, f"pass-{p}")


def _rows(batches, entity):
    for batch in batches:
        if _get(batch, "entity") == entity:
            columns = list(_get(batch, "columns"))
            return [dict(zip(columns, row)) for row in _get(batch, "rows")]
    return []


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)), key=lambda s: s.source_id)
    call_kw = {} if call is None else {"call": call}

    all_convs = []
    all_pairs = []
    rejections = []
    skipped = []
    extractions = []
    read_count = 0
    pv = None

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

        cc = _load("conv-chunker", repo_root)
        layout = 2
        if model is not None and cache_dir is not None:
            fe = _load("fact-extractor", repo_root)
            k1 = cc.chunk_conversations(convs, max_chars=max_chars, layout=1, repo_root=repo_root)[1]
            if all(fe.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        chunks = cc.chunk_conversations(convs, max_chars=max_chars, layout=layout, repo_root=repo_root)[1]
        spans = cc.render(convs, layout=layout)[1]

        if model is None:
            continue
        fe = _load("fact-extractor", repo_root)
        if pv is None:
            pv = prompt_version(repo_root)
        for p in range(1, passes + 1):
            pdir = _pass_dir(cache_dir, p)
            result = fe.extract(chunks, model=model, cache_dir=pdir, min_confidence=min_confidence,
                                repo_root=repo_root, **call_kw)
            kept = list(_get(result, "facts"))
            links = fe.link_supersedes(kept, model=model, cache_dir=pdir, min_confidence=min_confidence,
                                       repo_root=repo_root, **call_kw)
            kept = kept + list(links)
            pairs = [(f, cc.message_at(spans, _get(_get(_get(f, "evidence"), "location"), "start")))
                     for f in kept]
            if p == 1:
                all_pairs.extend(pairs)
                rejections.extend(_get(result, "rejected"))
            extractions.append({"source_id": source_id, "pass_no": p, "prompt_version": pv,
                                "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs]})

    cm = _load("conv-modeler", repo_root)
    cm_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        cm_reserved += list(lp.LEDGER_TABLES)
    result = cm.model_conversations(all_convs, all_pairs, reserved=cm_reserved, repo_root=repo_root)
    conv_model, batches = result[0], list(result[1])

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        entity_types = _get(conv_model, "entity_types")
        ledger = lp.record_and_detect(
            extractions, current, ledger_dir=ledger_dir, model_name=model, now=now,
            reserved=list(reserved) + [_get(e, "name") for e in entity_types],
            match_model=model, cache_dir=cache_dir,
            participants=_rows(batches, "participant"), entities=_rows(batches, "entity"),
            tables=tables, repo_root=repo_root, **call_kw)
        ledger_model = _get(ledger, "model")
        entity_types.extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches.extend(_get(ledger, "batches"))

    by_reason = {}
    for r in rejections:
        reason = _get(r, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=sum(len(_get(c, "messages")) for c in all_convs),
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
    )
