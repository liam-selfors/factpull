"""Conversation pipeline: read, chunk, extract and model conversation sources."""

import collections
import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

MEDIA_TYPES = {
    "message/rfc822": "email",
    "application/mbox": "email",
    "text/vtt": "transcript",
    "application/x-subrip": "transcript",
    "application/zip": "chat",
}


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
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    name = slug.replace("-", "_")
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if os.path.realpath(getattr(existing, "__file__", None) or "") == path:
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


def _read(kind, path, source_id, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(path, source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, source_id, repo_root=repo_root)]
    return list(_load("chat-reader", repo_root).read_slack_export(path, source_id, repo_root=repo_root))


def _extract_pass(fx, cc, chunks, spans, model, cache_dir, min_confidence, call, repo_root):
    kw = {} if call is None else {"call": call}
    result = fx.extract(chunks, model=model, cache_dir=cache_dir,
                        min_confidence=min_confidence, repo_root=repo_root, **kw)
    kept = list(_get(result, "facts"))
    kept = kept + list(fx.link_supersedes(kept, model=model, cache_dir=cache_dir,
                                          min_confidence=min_confidence, repo_root=repo_root, **kw))
    pairs = [(fact, cc.message_at(spans, _get(_get(_get(fact, "evidence"), "location"), "start")))
             for fact in kept]
    return pairs, list(_get(result, "rejected"))


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, repo_root: str = ".") -> ConvBuild:
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)
    cc = _load("conv-chunker", repo_root)
    skipped = []
    all_convs = []
    all_pairs = []
    rejections = []
    extractions = []
    read_count = 0
    for source in conv_sources:
        source_id = source.source_id
        try:
            convs = _read(MEDIA_TYPES[source.media_type], source.path, source_id, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        read_count += 1
        all_convs.extend(convs)
        chunked = cc.chunk_conversations(convs, max_chars=max_chars, repo_root=repo_root)
        chunks = chunked[1]
        spans = cc.render(convs)[1]
        if model is not None:
            fx = _load("fact-extractor", repo_root)
            version = prompt_version(repo_root)
            for p in range(1, passes + 1):
                if p == 1:
                    pass_cache = cache_dir
                else:
                    pass_cache = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
                pairs, rejected = _extract_pass(fx, cc, chunks, spans, model, pass_cache,
                                                min_confidence, call, repo_root)
                if p == 1:
                    all_pairs.extend(pairs)
                    rejections.extend(rejected)
                extractions.append({
                    "source_id": source_id,
                    "pass_no": p,
                    "prompt_version": version,
                    "facts": [[dataclasses.asdict(fact), message_id] for fact, message_id in pairs],
                })

    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)
    cm = _load("conv-modeler", repo_root)
    modeled = cm.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                     repo_root=repo_root)
    conv_model = modeled[0]
    batches = list(modeled[1])

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        entity_types = _get(conv_model, "entity_types")
        ledger_reserved = list(reserved) + [_get(et, "name") for et in entity_types]
        ledger = lp.record_and_detect(extractions, current, ledger_dir=ledger_dir,
                                      model_name=model, now=now, reserved=ledger_reserved,
                                      repo_root=repo_root)
        ledger_model = _get(ledger, "model")
        entity_types.extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))
        batches = batches + list(_get(ledger, "batches"))

    counts = collections.Counter(_get(r, "reason") for r in rejections)
    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=sum(len(_get(c, "messages")) for c in all_convs),
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: counts[k] for k in sorted(counts)},
        skipped=skipped,
        ledger=ledger,
    )
