"""Conversation pipeline: read, chunk, extract and model conversation sources."""

import importlib.util
import os
import sys
from dataclasses import dataclass

MEDIA_TYPES = {"message/rfc822": "email", "application/mbox": "email", "text/vtt": "transcript",
               "application/x-subrip": "transcript", "application/zip": "chat"}


@dataclass(eq=True)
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
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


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


def build_conversations(sources: list, *, model, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None,
                        repo_root: str = ".") -> ConvBuild:
    chunker = _load("conv-chunker", repo_root)
    modeler = _load("conv-modeler", repo_root)

    all_conversations = []
    pairs = []
    rejections = []
    skipped = []
    read_count = 0

    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: s.source_id)
    for source in conv_sources:
        try:
            conversations = _read(source, repo_root)
        except Exception as error:
            skipped.append([source.source_id, str(error)])
            continue
        read_count += 1
        all_conversations.extend(conversations)

        _text, chunks = chunker.chunk_conversations(
            conversations, max_chars=max_chars, repo_root=repo_root)
        _rendered, spans = chunker.render(conversations)

        if model is not None:
            extractor = _load("fact-extractor", repo_root)
            kwargs = {"model": model, "cache_dir": cache_dir,
                      "min_confidence": min_confidence, "repo_root": repo_root}
            if call is not None:
                kwargs["call"] = call
            result = extractor.extract(chunks, **kwargs)
            kept = list(_get(result, "facts"))
            rejections.extend(_get(result, "rejected"))
            kept = kept + list(extractor.link_supersedes(kept, **kwargs))
            for fact in kept:
                start = _get(_get(_get(fact, "evidence"), "location"), "start")
                pairs.append((fact, chunker.message_at(spans, start)))

    result = modeler.model_conversations(all_conversations, pairs,
                                         reserved=reserved, repo_root=repo_root)
    logical_model, batches = result[0], result[1]

    counts = {}
    for rejection in rejections:
        reason = _get(rejection, "reason")
        counts[reason] = counts.get(reason, 0) + 1

    return ConvBuild(
        model=logical_model,
        batches=list(batches),
        sources=read_count,
        conversations=len(all_conversations),
        messages=sum(len(_get(c, "messages")) for c in all_conversations),
        facts=len(pairs),
        rejected=len(rejections),
        rejected_by_reason={k: counts[k] for k in sorted(counts)},
        skipped=skipped,
    )
