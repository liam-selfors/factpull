"""Conversation pipeline: read, clean, chunk, extract and model every conversation source."""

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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) \
            and os.path.realpath(existing.__file__) == path:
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


def _fields(obj):
    if isinstance(obj, dict):
        return obj
    return vars(obj)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        object.__setattr__(obj, key, value)


def _clean(obj):
    count = 0
    for key, value in list(_fields(obj).items()):
        if isinstance(value, str):
            new, n = _SURROGATE.subn("\ufffd", value)
            if n:
                _set(obj, key, new)
                count += n
    return count


def _clean_source(conversations):
    total = 0
    locations = []
    for conv in conversations:
        total += _clean(conv)
        for participant in _get(conv, "participants"):
            total += _clean(participant)
        for message in _get(conv, "messages"):
            n = _clean(message)
            if n:
                total += n
                locations.append(_get(message, "location"))
    return total, (locations[0] if locations else None)


def _pass_dir(cache_dir, p):
    if p == 1:
        return cache_dir
    if cache_dir is None:
        return None
    return os.path.join(cache_dir, f"pass-{p}")


def _read(kind, source, cache_dir, repo_root):
    path, source_id = source.path, source.source_id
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


def _batch_dicts(batches, entity):
    out = []
    for batch in batches:
        if _get(batch, "entity") == entity:
            columns = list(_get(batch, "columns"))
            for row in _get(batch, "rows"):
                out.append(dict(zip(columns, row)))
    return out


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    chunker = _load("conv-chunker", repo_root)
    kw = {} if call is None else {"call": call}

    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)

    all_convs = []
    all_pairs = []
    extractions = []
    pass1 = []
    skipped = []
    replaced = []
    hashes = {}
    said = {}
    n_sources = n_convs = n_messages = n_facts = 0
    rejections = []

    for source in conv_sources:
        source_id = source.source_id
        if ledger_dir is not None:
            hashes[source_id] = source.content_hash
        try:
            convs = _read(MEDIA_TYPES[source.media_type], source, cache_dir, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue

        count, location = _clean_source(convs)
        if count:
            replaced.append([source_id, count, location])

        n_sources += 1
        n_convs += len(convs)
        for conv in convs:
            messages = _get(conv, "messages")
            n_messages += len(messages)
            for message in messages:
                time = _get(message, "sent_at")
                if time is None:
                    time = _get(conv, "started_at")
                if time is not None:
                    said.setdefault(_get(conv, "source_id"), {})[_get(message, "message_id")] = [
                        time, "time", _get(message, "sender")]
        all_convs.extend(convs)

        layout = 2
        if model is not None and cache_dir is not None:
            fe = _load("fact-extractor", repo_root)
            k1 = chunker.chunk_conversations(convs, max_chars=max_chars, layout=1, repo_root=repo_root)[1]
            if all(fe.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        chunks = chunker.chunk_conversations(convs, max_chars=max_chars, layout=layout,
                                             repo_root=repo_root)[1]
        spans = chunker.render(convs, layout=layout)[1]

        if model is None:
            continue
        fe = _load("fact-extractor", repo_root)
        for p in range(1, passes + 1):
            pdir = _pass_dir(cache_dir, p)
            result = fe.extract(chunks, model=model, cache_dir=pdir, min_confidence=min_confidence,
                                repo_root=repo_root, **kw)
            kept = list(_get(result, "facts"))
            kept.extend(fe.link_supersedes(kept, model=model, cache_dir=pdir,
                                           min_confidence=min_confidence, repo_root=repo_root, **kw))
            pairs = [(fact, chunker.message_at(
                spans, _get(_get(_get(fact, "evidence"), "location"), "start"))) for fact in kept]
            if p == 1:
                n_facts += len(kept)
                rejections.extend(_get(result, "rejected"))
                all_pairs.extend(pairs)
                pass1.append((len(extractions), len(pairs)))
            extractions.append({"source_id": source_id, "pass_no": p,
                                "prompt_version": prompt_version(repo_root),
                                "facts": [[dataclasses.asdict(fact), mid] for fact, mid in pairs]})

    modeler = _load("conv-modeler", repo_root)
    reserved_m = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        reserved_m = reserved_m + list(lp.LEDGER_TABLES)
    conv_model, conv_batches = modeler.model_conversations(all_convs, all_pairs, reserved=reserved_m,
                                                           repo_root=repo_root)
    batches = list(conv_batches)

    ledger = None
    if lp is not None:
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        entity_types = _get(conv_model, "entity_types")
        ledger = lp.record_and_detect(
            extractions, hashes, ledger_dir=ledger_dir, model_name=model, now=now,
            reserved=list(reserved) + [_get(et, "name") for et in entity_types],
            match_model=model, cache_dir=cache_dir,
            participants=_batch_dicts(conv_batches, "participant"),
            entities=_batch_dicts(conv_batches, "entity"),
            tables=tables, said=said, repo_root=repo_root, **kw)
        ledger_model = _get(ledger, "model")
        entity_types.extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        ledger_batches = list(_get(ledger, "batches"))

        fact_claims = _get(ledger, "fact_claims")
        ledger_current = _get(ledger, "current")
        current = []
        for ext_index, count in pass1:
            claims = fact_claims[ext_index]
            for j in range(count):
                key = claims[j]
                current.append([key, *ledger_current[key]] if key in ledger_current else None)
        new_batches = modeler.model_conversations(all_convs, all_pairs, reserved=reserved_m,
                                                  current=current, repo_root=repo_root)[1]
        batches = list(new_batches) + ledger_batches

    by_reason = {}
    for rejection in rejections:
        reason = _get(rejection, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(model=conv_model, batches=batches, sources=n_sources, conversations=n_convs,
                     messages=n_messages, facts=n_facts, rejected=len(rejections),
                     rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
                     skipped=skipped, ledger=ledger, replaced=replaced)
