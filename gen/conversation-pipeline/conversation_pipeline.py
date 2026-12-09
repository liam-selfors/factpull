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
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def is_conversation_source(source) -> bool:
    return source.media_type in MEDIA_TYPES


def build_conversations(sources, *, model, cache_dir=None, max_chars=6000,
                        min_confidence=0.5, reserved=(), call=None, repo_root="."):
    email_reader = _load("email-reader", repo_root)
    transcript_reader = _load("transcript-reader", repo_root)
    chat_reader = _load("chat-reader", repo_root)
    conv_chunker = _load("conv-chunker", repo_root)
    fact_extractor = _load("fact-extractor", repo_root)
    conv_modeler = _load("conv-modeler", repo_root)

    convs_all = []
    pairs = []
    skipped = []
    n_sources = 0
    n_facts = 0
    n_rejected = 0

    chosen = sorted((s for s in sources if is_conversation_source(s)), key=lambda s: s.source_id)
    for source in chosen:
        kind = MEDIA_TYPES[source.media_type]
        try:
            if kind == "email":
                conversations = list(email_reader.read_email(source.path, source.source_id, repo_root=repo_root))
            elif kind == "transcript":
                conversations = [transcript_reader.read_transcript(source.path, source.source_id,
                                                                   repo_root=repo_root)]
            else:
                conversations = list(chat_reader.read_slack_export(source.path, source.source_id,
                                                                   repo_root=repo_root))
        except Exception as error:
            skipped.append([source.source_id, str(error)])
            continue
        n_sources += 1
        convs_all.extend(conversations)

        _text, chunks = conv_chunker.chunk_conversations(conversations, max_chars=max_chars,
                                                         repo_root=repo_root)
        _rendered, spans = conv_chunker.render(conversations)

        if model is not None:
            kwargs = {"model": model, "cache_dir": cache_dir, "min_confidence": min_confidence,
                      "repo_root": repo_root}
            if call is not None:
                kwargs["call"] = call
            result = fact_extractor.extract(chunks, **kwargs)
            kept = list(_get(result, "facts"))
            n_rejected += len(_get(result, "rejected"))
            kept = kept + list(fact_extractor.link_supersedes(kept, **kwargs))
            n_facts += len(kept)
            for fact in kept:
                start = _get(_get(_get(fact, "evidence"), "location"), "start")
                pairs.append((fact, conv_chunker.message_at(spans, start)))

    logical_model, batches = conv_modeler.model_conversations(convs_all, pairs, reserved=reserved,
                                                              repo_root=repo_root)
    n_messages = sum(len(_get(c, "messages")) for c in convs_all)
    return ConvBuild(logical_model, list(batches), n_sources, len(convs_all), n_messages,
                     n_facts, n_rejected, skipped)
