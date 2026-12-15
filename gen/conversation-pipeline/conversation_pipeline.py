"""Conversation pipeline: read, chunk, extract and model conversation sources."""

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
    "application/pdf": "document",
    "text/html": "document",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "document",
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


def _g(obj, name):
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
    mod_file = getattr(mod, "__file__", None) if mod is not None else None
    if mod_file and os.path.realpath(mod_file) == path:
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


def _read(kind, path, source_id, repo_root):
    if kind == "email":
        return list(_load("email-reader", repo_root).read_email(path, source_id, repo_root=repo_root))
    if kind == "transcript":
        return [_load("transcript-reader", repo_root).read_transcript(path, source_id, repo_root=repo_root)]
    if kind == "chat":
        return list(_load("chat-reader", repo_root).read_slack_export(path, source_id, repo_root=repo_root))
    return [_load("document-reader", repo_root).read_document(path, source_id, repo_root=repo_root)]


def _rows_as_dicts(batches, entity):
    out = []
    for batch in batches:
        if _g(batch, "entity") == entity:
            columns = list(_g(batch, "columns"))
            for row in _g(batch, "rows"):
                out.append(dict(zip(columns, row)))
    return out


def build_conversations(sources, *, model, cache_dir=None, max_chars=6000,
                        min_confidence=0.5, reserved=(), call=None, passes=1,
                        ledger_dir=None, now=None, tables=(), repo_root="."):
    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)

    all_convs = []
    all_pairs = []
    rejections = []
    skipped = []
    extractions = []
    current = {}
    read_count = 0
    pv = None

    for source in conv_sources:
        source_id = source.source_id
        if ledger_dir is not None:
            current[source_id] = source.content_hash
        kind = MEDIA_TYPES[source.media_type]
        try:
            convs = _read(kind, source.path, source_id, repo_root)
        except Exception as error:
            skipped.append([source_id, str(error)])
            continue
        read_count += 1
        all_convs.extend(convs)

        chunker = _load("conv-chunker", repo_root)
        chunked = chunker.chunk_conversations(convs, max_chars=max_chars, repo_root=repo_root)
        chunks = chunked[1]
        spans = chunker.render(convs)[1]

        if model is None:
            continue
        fx = _load("fact-extractor", repo_root)
        for p in range(1, passes + 1):
            if p == 1:
                cd = cache_dir
            else:
                cd = None if cache_dir is None else os.path.join(cache_dir, f"pass-{p}")
            kwargs = {"model": model, "cache_dir": cd,
                      "min_confidence": min_confidence, "repo_root": repo_root}
            if call is not None:
                kwargs["call"] = call
            result = fx.extract(chunks, **kwargs)
            kept = list(_g(result, "facts"))
            kept.extend(fx.link_supersedes(kept, **kwargs))
            pairs = []
            for fact in kept:
                start = _g(_g(_g(fact, "evidence"), "location"), "start")
                pairs.append((fact, chunker.message_at(spans, start)))
            if p == 1:
                all_pairs.extend(pairs)
                rejections.extend(_g(result, "rejected"))
            if ledger_dir is not None:
                if pv is None:
                    pv = prompt_version(repo_root)
                extractions.append({
                    "source_id": source_id,
                    "pass_no": p,
                    "prompt_version": pv,
                    "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs],
                })

    modeler = _load("conv-modeler", repo_root)
    model_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved.extend(lp.LEDGER_TABLES)
    modeled = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                          repo_root=repo_root)
    conv_model = modeled[0]
    batches = list(modeled[1])

    ledger = None
    if ledger_dir is not None:
        entity_names = [_g(et, "name") for et in _g(conv_model, "entity_types")]
        kwargs = {
            "ledger_dir": ledger_dir,
            "model_name": model,
            "now": now,
            "reserved": list(reserved) + entity_names,
            "match_model": model,
            "cache_dir": cache_dir,
            "participants": _rows_as_dicts(batches, "participant"),
            "entities": _rows_as_dicts(batches, "entity"),
            "tables": tables,
            "repo_root": repo_root,
        }
        if call is not None:
            kwargs["call"] = call
        ledger = lp.record_and_detect(extractions, current, **kwargs)
        ledger_model = _g(ledger, "model")
        _g(conv_model, "entity_types").extend(_g(ledger_model, "entity_types"))
        _g(conv_model, "relationships").extend(_g(ledger_model, "relationships"))
        batches.extend(_g(ledger, "batches"))

    by_reason = {}
    for rejection in rejections:
        reason = _g(rejection, "reason")
        by_reason[reason] = by_reason.get(reason, 0) + 1

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=read_count,
        conversations=len(all_convs),
        messages=sum(len(_g(c, "messages")) for c in all_convs),
        facts=len(all_pairs),
        rejected=len(rejections),
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
    )
