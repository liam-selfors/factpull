"""Conversation pipeline: reads conversation sources, chunks, extracts facts and models them."""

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
            return d
        d = parent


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


def is_conversation_source(source) -> bool:
    return _get(source, "media_type") in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (_get(fx, "SYSTEM_PROMPT") + "\n" + _get(fx, "LINK_PROMPT") + "\n"
            + json.dumps([_get(fx, "SCHEMA"), _get(fx, "LINK_SCHEMA")], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _clean_obj(obj):
    count = 0
    attrs = vars(obj)
    for key, value in list(attrs.items()):
        if isinstance(value, str):
            n = len(_SURROGATE.findall(value))
            if n:
                setattr(obj, key, _SURROGATE.sub("\ufffd", value))
                count += n
    return count


def _clean(conversations):
    total = 0
    location = None
    found = False
    for conv in conversations:
        total += _clean_obj(conv)
        for participant in _get(conv, "participants"):
            total += _clean_obj(participant)
        for message in _get(conv, "messages"):
            n = _clean_obj(message)
            total += n
            if n and not found:
                found = True
                location = _get(message, "location")
    return total, location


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


def _batch_dicts(batches, entity):
    out = []
    for b in batches:
        if _get(b, "entity") == entity:
            columns = list(_get(b, "columns"))
            for row in _get(b, "rows"):
                out.append(dict(zip(columns, row)))
    return out


def build_conversations(sources: list, *, model=None, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    chunker = _load("conv-chunker", repo_root)
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: _get(s, "source_id"))
    call_kw = {"call": call} if call is not None else {}

    skipped = []
    replaced = []
    all_convs = []
    all_pairs = []
    pair_refs = []
    extractions = []
    said = {}
    n_sources = 0
    n_messages = 0
    n_facts = 0
    rejections = []
    version = None

    def pass_dir(p):
        if p == 1:
            return cache_dir
        return os.path.join(cache_dir, f"pass-{p}") if cache_dir is not None else None

    for source in conv_sources:
        source_id = _get(source, "source_id")
        kind = MEDIA_TYPES[_get(source, "media_type")]
        try:
            conversations = _read(kind, _get(source, "path"), source_id, cache_dir, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue

        count, location = _clean(conversations)
        if count:
            replaced.append([source_id, count, location])

        n_sources += 1
        all_convs.extend(conversations)
        for conv in conversations:
            messages = _get(conv, "messages")
            n_messages += len(messages)
            for message in messages:
                time = _get(message, "sent_at")
                if time is None:
                    time = _get(conv, "started_at")
                if time is not None:
                    said.setdefault(source_id, {})[_get(message, "message_id")] = [
                        time, "time", _get(message, "sender")]

        layout = 2
        if model is not None and cache_dir is not None:
            fx = _load("fact-extractor", repo_root)
            _, k1 = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=1,
                                                repo_root=repo_root)
            if all(fx.is_cached(k1, model=model, cache_dir=pass_dir(p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        _, chunks = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=layout,
                                                repo_root=repo_root)
        _, spans = chunker.render(conversations, layout=layout)

        if model is not None:
            fx = _load("fact-extractor", repo_root)
            if version is None:
                version = prompt_version(repo_root)
            for p in range(1, passes + 1):
                cd = pass_dir(p)
                result = fx.extract(chunks, model=model, cache_dir=cd, min_confidence=min_confidence,
                                    repo_root=repo_root, **call_kw)
                kept = list(_get(result, "facts"))
                links = fx.link_supersedes(kept, model=model, cache_dir=cd,
                                           min_confidence=min_confidence, repo_root=repo_root, **call_kw)
                kept = kept + list(links)
                pairs = [(fact, chunker.message_at(
                    spans, _get(_get(_get(fact, "evidence"), "location"), "start"))) for fact in kept]
                if p == 1:
                    ext_index = len(extractions)
                    for pos, pair in enumerate(pairs):
                        all_pairs.append(pair)
                        pair_refs.append((ext_index, pos))
                    n_facts += len(kept)
                    rejections.extend(_get(result, "rejected"))
                extractions.append({"source_id": source_id, "pass_no": p, "prompt_version": version,
                                    "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs]})

    modeler = _load("conv-modeler", repo_root)
    conv_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        conv_reserved = conv_reserved + list(_get(lp, "LEDGER_TABLES"))
    conv_model, conv_batches = modeler.model_conversations(all_convs, all_pairs, reserved=conv_reserved,
                                                           repo_root=repo_root)
    batches = list(conv_batches)

    ledger = None
    if ledger_dir is not None:
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        hashes = {_get(s, "source_id"): _get(s, "content_hash") for s in conv_sources}
        cl = _load("correction-ledger", repo_root)

        def correct(led):
            return cl.apply(led, hashes, cl.read(ledger_dir), repo_root=repo_root)

        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]
        ledger = lp.record_and_detect(
            extractions, hashes, ledger_dir=ledger_dir, model_name=model, now=now,
            reserved=list(reserved) + type_names, match_model=model, cache_dir=cache_dir,
            participants=_batch_dicts(conv_batches, "participant"),
            entities=_batch_dicts(conv_batches, "entity"), tables=tables, said=said,
            correct=correct, repo_root=repo_root, **call_kw)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        ledger_batches = list(_get(ledger, "batches"))

        fact_claims = _get(ledger, "fact_claims")
        ledger_current = _get(ledger, "current")
        current = []
        for ext_index, pos in pair_refs:
            key = fact_claims[ext_index][pos]
            if key in ledger_current:
                current.append([key, *ledger_current[key]])
            else:
                current.append(None)
        _, new_batches = modeler.model_conversations(all_convs, all_pairs, reserved=conv_reserved,
                                                     current=current, repo_root=repo_root)
        batches = list(new_batches) + ledger_batches

    by_reason = {}
    for r in rejections:
        reason = _get(r, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=n_sources,
        conversations=len(all_convs),
        messages=n_messages,
        facts=n_facts,
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
        replaced=replaced,
    )
