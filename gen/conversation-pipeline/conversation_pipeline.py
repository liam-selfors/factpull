"""Conversation pipeline: read, clean, chunk, extract and model conversation sources."""

import dataclasses
import datetime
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

_SURROGATE = re.compile("[\ud800-\udfff]")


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
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source):
    return _get(source, "media_type") in MEDIA_TYPES


def prompt_version(repo_root="."):
    fe = _load("fact-extractor", repo_root)
    text = (fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
            + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(source, cache_dir, repo_root):
    kind = MEDIA_TYPES[_get(source, "media_type")]
    path = _get(source, "path")
    sid = _get(source, "source_id")
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(path, sid, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, sid, repo_root=repo_root)]
    if kind == "chat":
        return list(_load("chat-reader", repo_root).read_slack_export(path, sid, repo_root=repo_root))
    if kind == "document":
        return [_load("document-reader", repo_root).read_document(path, sid, repo_root=repo_root)]
    return [_load("audio-reader", repo_root).read_audio(path, sid, cache_dir=cache_dir, repo_root=repo_root)]


def _clean_fields(obj):
    count = 0
    if isinstance(obj, dict):
        names = list(obj)
    else:
        names = [f.name for f in dataclasses.fields(obj)]
    for name in names:
        value = _get(obj, name)
        if isinstance(value, str):
            found = len(_SURROGATE.findall(value))
            if found:
                cleaned = _SURROGATE.sub("\ufffd", value)
                if isinstance(obj, dict):
                    obj[name] = cleaned
                else:
                    object.__setattr__(obj, name, cleaned)
                count += found
    return count


def _clean(conversations):
    total = 0
    location = None
    for conv in conversations:
        total += _clean_fields(conv)
        for participant in _get(conv, "participants"):
            total += _clean_fields(participant)
        for message in _get(conv, "messages"):
            found = _clean_fields(message)
            if found and location is None and total == total:
                if not any(True for _ in ()):
                    pass
            if found and location is None:
                location = _get(message, "location")
            total += found
    return total, location


def _pass_dir(cache_dir, p):
    if p == 1:
        return cache_dir
    if cache_dir is None:
        return None
    return os.path.join(cache_dir, f"pass-{p}")


def build_conversations(sources, *, model, cache_dir=None, max_chars=6000, min_confidence=0.5,
                        reserved=(), call=None, passes=1, ledger_dir=None, now=None, tables=(),
                        repo_root="."):
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    chunker = _load("conv-chunker", repo_root)
    call_kw = {} if call is None else {"call": call}

    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: _get(s, "source_id"))

    read = []
    skipped = []
    replaced = []
    all_conversations = []
    all_pairs = []
    extractions = []
    facts_count = 0
    rejections = []

    for source in conv_sources:
        sid = _get(source, "source_id")
        try:
            conversations = _read(source, cache_dir, repo_root)
        except Exception as error:
            skipped.append([sid, str(error)])
            continue

        count, location = _clean(conversations)
        if count:
            replaced.append([sid, count, location])

        layout = 2
        if model is not None and cache_dir is not None:
            fe = _load("fact-extractor", repo_root)
            _, k1 = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=1,
                                                repo_root=repo_root)
            if all(fe.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        _, chunks = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=layout,
                                                repo_root=repo_root)
        _, spans = chunker.render(conversations, layout=layout)

        read.append((sid, conversations))
        all_conversations.extend(conversations)

        if model is not None:
            fe = _load("fact-extractor", repo_root)
            for p in range(1, passes + 1):
                pdir = _pass_dir(cache_dir, p)
                result = fe.extract(chunks, model=model, cache_dir=pdir, min_confidence=min_confidence,
                                    repo_root=repo_root, **call_kw)
                kept = list(_get(result, "facts"))
                kept += list(fe.link_supersedes(kept, model=model, cache_dir=pdir,
                                                min_confidence=min_confidence, repo_root=repo_root,
                                                **call_kw))
                pairs = [(fact, chunker.message_at(
                    spans, _get(_get(_get(fact, "evidence"), "location"), "start"))) for fact in kept]
                if p == 1:
                    all_pairs.extend(pairs)
                    facts_count += len(kept)
                    rejections.extend(_get(result, "rejected"))
                extractions.append({"source_id": sid, "pass_no": p,
                                    "prompt_version": prompt_version(repo_root),
                                    "facts": [[dataclasses.asdict(fact), mid] for fact, mid in pairs]})

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved += list(lp.LEDGER_TABLES)
    conv_model, batches = modeler.model_conversations(all_conversations, all_pairs,
                                                      reserved=model_reserved, repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        current = {_get(s, "source_id"): _get(s, "content_hash") for s in conv_sources}
        said = {}
        for sid, conversations in read:
            for conv in conversations:
                started_at = _get(conv, "started_at")
                for message in _get(conv, "messages"):
                    sent_at = _get(message, "sent_at")
                    when = sent_at if sent_at is not None else started_at
                    if when is not None:
                        said.setdefault(sid, {})[_get(message, "message_id")] = [when, "time"]
        participants = []
        entities = []
        for batch in batches:
            entity = _get(batch, "entity")
            columns = list(_get(batch, "columns"))
            if entity == "participant":
                participants = [dict(zip(columns, row)) for row in _get(batch, "rows")]
            if entity == "entity":
                entities = [dict(zip(columns, row)) for row in _get(batch, "rows")]
        ledger_reserved = list(reserved) + [_get(et, "name") for et in _get(conv_model, "entity_types")]
        ledger = lp.record_and_detect(extractions, current, ledger_dir=ledger_dir, model_name=model,
                                      now=now, reserved=ledger_reserved, match_model=model,
                                      cache_dir=cache_dir, participants=participants, entities=entities,
                                      tables=tables, said=said, repo_root=repo_root, **call_kw)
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
        sources=len(read),
        conversations=len(all_conversations),
        messages=sum(len(_get(conv, "messages")) for conv in all_conversations),
        facts=facts_count,
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
        replaced=replaced,
    )
