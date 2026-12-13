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
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _read(source, repo_root):
    kind = MEDIA_TYPES[source.media_type]
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(
            source.path, source.source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(
            source.path, source.source_id, repo_root=repo_root)]
    return list(_load("chat-reader", repo_root).read_slack_export(
        source.path, source.source_id, repo_root=repo_root))


def _extract_pass(fx, chunker, chunks, spans, model, cache_dir, min_confidence, call, repo_root):
    kwargs = {"model": model, "cache_dir": cache_dir, "min_confidence": min_confidence,
              "repo_root": repo_root}
    if call is not None:
        kwargs["call"] = call
    result = fx.extract(chunks, **kwargs)
    kept = list(_get(result, "facts"))
    rejected = list(_get(result, "rejected"))
    kept = kept + list(fx.link_supersedes(list(kept), **kwargs))
    pairs = []
    for fact in kept:
        start = _get(_get(_get(fact, "evidence"), "location"), "start")
        pairs.append((fact, chunker.message_at(spans, start)))
    return pairs, rejected


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)
    chunker = _load("conv-chunker", repo_root)
    fx = _load("fact-extractor", repo_root) if model is not None else None

    all_conversations = []
    all_pairs = []
    all_rejected = []
    extractions = []
    skipped = []
    read_count = 0

    for source in conv_sources:
        try:
            conversations = _read(source, repo_root)
        except Exception as error:
            skipped.append([source.source_id, str(error)])
            continue
        read_count += 1
        all_conversations.extend(conversations)
        _text, chunks = chunker.chunk_conversations(conversations, max_chars=max_chars,
                                                    repo_root=repo_root)
        spans = chunker.render(conversations)[1]
        if model is None:
            continue
        for p in range(1, passes + 1):
            if p == 1:
                pass_cache = cache_dir
            else:
                pass_cache = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
            pairs, rejected = _extract_pass(fx, chunker, chunks, spans, model, pass_cache,
                                            min_confidence, call, repo_root)
            if p == 1:
                all_pairs.extend(pairs)
                all_rejected.extend(rejected)
            extractions.append({
                "source_id": source.source_id,
                "pass_no": p,
                "prompt_version": prompt_version(repo_root),
                "facts": [[dataclasses.asdict(fact), message_id] for fact, message_id in pairs],
            })

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)
    conv_model, batches = modeler.model_conversations(all_conversations, all_pairs,
                                                      reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]
        by_entity = {}
        for batch in batches:
            columns = list(_get(batch, "columns"))
            by_entity.setdefault(_get(batch, "entity"),
                                 [dict(zip(columns, row)) for row in _get(batch, "rows")])
        kwargs = {
            "ledger_dir": ledger_dir,
            "model_name": model,
            "now": now,
            "reserved": list(reserved) + type_names,
            "match_model": model,
            "cache_dir": cache_dir,
            "participants": by_entity["participant"],
            "entities": by_entity["entity"],
            "tables": tables,
            "repo_root": repo_root,
        }
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, current, **kwargs)
        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches = batches + list(_get(ledger, "batches"))

    counts = {}
    for rejection in all_rejected:
        reason = _get(rejection, "reason")
        counts[reason] = counts.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_conversations),
        messages=sum(len(_get(c, "messages")) for c in all_conversations),
        facts=len(all_pairs),
        rejected=len(all_rejected),
        rejected_by_reason={k: counts[k] for k in sorted(counts)},
        skipped=skipped,
        ledger=ledger,
    )
