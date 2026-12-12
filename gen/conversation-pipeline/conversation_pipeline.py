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
    parent = os.path.dirname(d)
    while os.path.basename(d) != "gen" and parent != d:
        d = parent
        parent = os.path.dirname(d)
    return parent


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fe = _load("fact-extractor", repo_root)
    text = (fe.SYSTEM_PROMPT + "\n" + fe.LINK_PROMPT + "\n"
            + json.dumps([fe.SCHEMA, fe.LINK_SCHEMA], sort_keys=True))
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


def _extract_pass(fe, cc, chunks, spans, model, cache_dir, min_confidence, call, repo_root):
    kwargs = {"model": model, "cache_dir": cache_dir, "min_confidence": min_confidence,
              "repo_root": repo_root}
    if call is not None:
        kwargs["call"] = call
    result = fe.extract(chunks, **kwargs)
    kept = list(_get(result, "facts"))
    kept.extend(list(fe.link_supersedes(list(kept), **kwargs)))
    rejected = list(_get(result, "rejected"))
    pairs = [(fact, cc.message_at(spans, _get(_get(_get(fact, "evidence"), "location"), "start")))
             for fact in kept]
    return pairs, rejected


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
    conv_sources = sorted([s for s in sources if is_conversation_source(s)],
                          key=lambda s: s.source_id)
    cc = _load("conv-chunker", repo_root)
    all_convs = []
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
        all_convs.extend(conversations)
        _, chunks = cc.chunk_conversations(conversations, max_chars=max_chars, repo_root=repo_root)
        _, spans = cc.render(conversations)
        if model is not None:
            fe = _load("fact-extractor", repo_root)
            version = prompt_version(repo_root)
            for p in range(1, passes + 1):
                pass_cache = cache_dir
                if p > 1:
                    pass_cache = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
                pairs, rejected = _extract_pass(fe, cc, chunks, spans, model, pass_cache,
                                                min_confidence, call, repo_root)
                if p == 1:
                    all_pairs.extend(pairs)
                    all_rejected.extend(rejected)
                extractions.append({
                    "source_id": source.source_id,
                    "pass_no": p,
                    "prompt_version": version,
                    "facts": [[dataclasses.asdict(fact), mid] for fact, mid in pairs],
                })

    cm = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved = model_reserved + list(lp.LEDGER_TABLES)
    conv_model, conv_batches = cm.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(conv_batches)

    ledger = None
    if ledger_dir is not None:
        current = {s.source_id: s.content_hash for s in conv_sources}
        entity_types = _get(conv_model, "entity_types")
        ledger_reserved = list(reserved) + [_get(et, "name") for et in entity_types]
        kwargs = {
            "ledger_dir": ledger_dir, "model_name": model, "now": now,
            "reserved": ledger_reserved, "match_model": model, "cache_dir": cache_dir,
            "participants": _batch_dicts(batches, "participant"),
            "entities": _batch_dicts(batches, "entity"),
            "tables": tables, "repo_root": repo_root,
        }
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, current, **kwargs)
        ledger_model = _get(ledger, "model")
        entity_types.extend(list(_get(ledger_model, "entity_types")))
        _get(conv_model, "relationships").extend(list(_get(ledger_model, "relationships")))
        batches.extend(list(_get(ledger, "batches")))

    by_reason = {}
    for rejection in all_rejected:
        reason = _get(rejection, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=sum(len(_get(c, "messages")) for c in all_convs),
        facts=len(all_pairs),
        rejected=len(all_rejected),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
    )
