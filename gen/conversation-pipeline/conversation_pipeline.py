"""Conversation pipeline: read, chunk, extract and model every conversation source."""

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
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        root = _tool_root()
        if root is not None:
            directory = os.path.join(root, "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return getattr(source, "media_type") in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fe = _load("fact-extractor", repo_root)
    text = (fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
            + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _clean_obj(obj):
    count = 0
    items = list(obj.items()) if isinstance(obj, dict) else list(vars(obj).items())
    for key, value in items:
        if isinstance(value, str):
            new, n = _SURROGATE.subn("\ufffd", value)
            if n:
                if isinstance(obj, dict):
                    obj[key] = new
                else:
                    setattr(obj, key, new)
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


def _rows(batches, entity):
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
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    chunker = _load("conv-chunker", repo_root)
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: getattr(s, "source_id"))

    all_convs = []
    all_pairs = []
    pair_refs = []
    rejections = []
    extractions = []
    skipped = []
    replaced = []
    said = {}
    read_count = 0
    message_count = 0
    conv_count = 0
    pv = None

    def pass_dir(p):
        if p == 1 or cache_dir is None:
            return cache_dir
        return os.path.join(cache_dir, f"pass-{p}")

    for source in conv_sources:
        source_id = getattr(source, "source_id")
        kind = MEDIA_TYPES[getattr(source, "media_type")]
        try:
            conversations = _read(kind, getattr(source, "path"), source_id, cache_dir, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        read_count += 1

        n, location = _clean(conversations)
        if n:
            replaced.append([source_id, n, location])

        layout = 2
        if model is not None and cache_dir is not None:
            fe = _load("fact-extractor", repo_root)
            k1 = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=1,
                                             repo_root=repo_root)[1]
            if all(fe.is_cached(k1, model=model, cache_dir=pass_dir(p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        chunks = chunker.chunk_conversations(conversations, max_chars=max_chars, layout=layout,
                                             repo_root=repo_root)[1]
        spans = chunker.render(conversations, layout=layout)[1]

        if model is not None:
            fe = _load("fact-extractor", repo_root)
            if pv is None:
                pv = prompt_version(repo_root)
            for p in range(1, passes + 1):
                kwargs = {"model": model, "cache_dir": pass_dir(p),
                          "min_confidence": min_confidence, "repo_root": repo_root}
                if call is not None:
                    kwargs["call"] = call
                result = fe.extract(chunks, **kwargs)
                kept = list(_get(result, "facts"))
                kept = kept + list(fe.link_supersedes(kept, **kwargs))
                pairs = [(fact, chunker.message_at(
                    spans, _get(_get(_get(fact, "evidence"), "location"), "start")))
                    for fact in kept]
                if p == 1:
                    for pos, pair in enumerate(pairs):
                        all_pairs.append(pair)
                        pair_refs.append((len(extractions), pos))
                    rejections.extend(_get(result, "rejected"))
                extractions.append({"source_id": source_id, "pass_no": p, "prompt_version": pv,
                                    "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs]})

        for conv in conversations:
            conv_count += 1
            started_at = _get(conv, "started_at")
            for message in _get(conv, "messages"):
                message_count += 1
                sent_at = _get(message, "sent_at")
                time = sent_at if sent_at is not None else started_at
                if time is not None:
                    said.setdefault(_get(conv, "source_id"), {})[_get(message, "message_id")] = [
                        time, "time", _get(message, "sender")]
        all_convs.extend(conversations)

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)
    conv_model, batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        cl = _load("correction-ledger", repo_root)
        hashes = {getattr(s, "source_id"): getattr(s, "content_hash") for s in conv_sources}

        def correct(led):
            return cl.apply(led, hashes, cl.read(ledger_dir), repo_root=repo_root)

        entity_types = _get(conv_model, "entity_types")
        kwargs = {"ledger_dir": ledger_dir, "model_name": model, "now": now,
                  "reserved": list(reserved) + [_get(e, "name") for e in entity_types],
                  "match_model": model, "cache_dir": cache_dir,
                  "participants": _rows(batches, "participant"),
                  "entities": _rows(batches, "entity"),
                  "tables": tables, "said": said, "correct": correct, "repo_root": repo_root}
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, hashes, **kwargs)
        ledger_model = _get(ledger, "model")
        entity_types.extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))

        fact_claims = _get(ledger, "fact_claims")
        ledger_current = _get(ledger, "current")
        fact_corrections = _get(ledger, "fact_corrections")
        current = []
        for i, j in pair_refs:
            key = fact_claims[i][j]
            if key in ledger_current:
                correction = None
                if i < len(fact_corrections) and j < len(fact_corrections[i]):
                    correction = fact_corrections[i][j]
                current.append([key, *ledger_current[key], correction])
            else:
                current.append(None)
        new_batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                  current=current, repo_root=repo_root)[1]
        batches = list(new_batches) + list(_get(ledger, "batches"))

    by_reason = {}
    for rejection in rejections:
        reason = _get(rejection, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=conv_count,
        messages=message_count,
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
        replaced=replaced,
    )
