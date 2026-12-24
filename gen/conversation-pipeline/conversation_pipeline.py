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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def is_conversation_source(source) -> bool:
    return _get(source, "media_type") in MEDIA_TYPES


def prompt_version(repo_root: str = ".") -> str:
    fx = _load("fact-extractor", repo_root)
    text = (fx.SYSTEM_PROMPT + "\n" + fx.LINK_PROMPT + "\n"
            + json.dumps([fx.SCHEMA, fx.LINK_SCHEMA], sort_keys=True))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _clean_obj(obj):
    n = 0
    for key, value in list(vars(obj).items()):
        if isinstance(value, str):
            new, k = _SURROGATE.subn("\ufffd", value)
            if k:
                object.__setattr__(obj, key, new)
                n += k
    return n


def _clean(conversations):
    total = 0
    first = None
    found = False
    for conv in conversations:
        total += _clean_obj(conv)
        for p in conv.participants:
            total += _clean_obj(p)
        for m in conv.messages:
            k = _clean_obj(m)
            total += k
            if k and not found:
                found = True
                first = m.location
    return total, first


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


def _pass_dir(cache_dir, p):
    if p == 1 or cache_dir is None:
        return cache_dir
    return os.path.join(cache_dir, f"pass-{p}")


def build_conversations(sources: list, *, model=None, cache_dir=None, max_chars: int = 6000,
                        min_confidence: float = 0.5, reserved=(), call=None, passes: int = 1,
                        ledger_dir=None, now=None, tables=(), repo_root: str = ".") -> ConvBuild:
    cc = _load("conv-chunker", repo_root)
    cm = _load("conv-modeler", repo_root)
    kw = {} if call is None else {"call": call}

    conv_sources = sorted((s for s in sources if is_conversation_source(s)),
                          key=lambda s: _get(s, "source_id"))

    all_convs = []
    all_pairs = []
    pair_refs = []
    extractions = []
    skipped = []
    replaced = []
    said = {}
    n_sources = 0
    n_messages = 0
    n_rejected = 0
    by_reason = {}
    pv = None

    for src in conv_sources:
        sid = _get(src, "source_id")
        kind = MEDIA_TYPES[_get(src, "media_type")]
        try:
            convs = _read(kind, _get(src, "path"), sid, cache_dir, repo_root)
        except Exception as error:
            skipped.append([sid, str(error)])
            continue

        count, loc = _clean(convs)
        if count:
            replaced.append([sid, count, loc])

        n_sources += 1
        all_convs.extend(convs)
        for conv in convs:
            n_messages += len(conv.messages)
            for m in conv.messages:
                t = m.sent_at if m.sent_at is not None else conv.started_at
                if t is not None:
                    said.setdefault(sid, {})[m.message_id] = [t, "time", m.sender]

        if model is None:
            continue

        fx = _load("fact-extractor", repo_root)
        layout = 2
        if cache_dir is not None:
            k1 = cc.chunk_conversations(convs, max_chars=max_chars, layout=1, repo_root=repo_root)[1]
            if all(fx.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        chunks = cc.chunk_conversations(convs, max_chars=max_chars, layout=layout, repo_root=repo_root)[1]
        spans = cc.render(convs, layout=layout)[1]
        if pv is None:
            pv = prompt_version(repo_root)

        for p in range(1, passes + 1):
            pdir = _pass_dir(cache_dir, p)
            res = fx.extract(chunks, model=model, cache_dir=pdir, min_confidence=min_confidence,
                             repo_root=repo_root, **kw)
            facts = list(_get(res, "facts"))
            facts.extend(fx.link_supersedes(facts, model=model, cache_dir=pdir,
                                            min_confidence=min_confidence, repo_root=repo_root, **kw))
            pairs = [(f, cc.message_at(spans, _get(_get(_get(f, "evidence"), "location"), "start")))
                     for f in facts]
            if p == 1:
                ext_index = len(extractions)
                for pos, pair in enumerate(pairs):
                    all_pairs.append(pair)
                    pair_refs.append((ext_index, pos))
                for r in _get(res, "rejected"):
                    n_rejected += 1
                    reason = _get(r, "reason")
                    by_reason[reason] = by_reason.get(reason, 0) + 1
            extractions.append({"source_id": sid, "pass_no": p, "prompt_version": pv,
                                "facts": [[dataclasses.asdict(f), mid] for f, mid in pairs]})

    conv_reserved = list(reserved)
    lp = None
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        conv_reserved = conv_reserved + list(lp.LEDGER_TABLES)

    conv_model, batches = cm.model_conversations(all_convs, all_pairs, reserved=conv_reserved,
                                                 repo_root=repo_root)
    batches = list(batches)
    ledger = None

    if ledger_dir is not None:
        if now is None:
            now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        hashes = {_get(s, "source_id"): _get(s, "content_hash") for s in conv_sources}
        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]

        def rows_of(entity):
            out = []
            for b in batches:
                if _get(b, "entity") == entity:
                    cols = list(_get(b, "columns"))
                    out.extend(dict(zip(cols, row)) for row in _get(b, "rows"))
            return out

        ledger = lp.record_and_detect(
            extractions, hashes, ledger_dir=ledger_dir, model_name=model, now=now,
            reserved=list(reserved) + type_names, match_model=model, cache_dir=cache_dir,
            participants=rows_of("participant"), entities=rows_of("entity"), tables=tables,
            said=said, repo_root=repo_root, **kw)

        ledger_model = _get(ledger, "model")
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))

        fact_claims = _get(ledger, "fact_claims")
        ledger_current = _get(ledger, "current")
        current = []
        for ext_index, pos in pair_refs:
            key = fact_claims[ext_index][pos]
            if key in ledger_current:
                current.append([key, *ledger_current[key]])
            else:
                current.append(None)
        _, new_batches = cm.model_conversations(all_convs, all_pairs, reserved=conv_reserved,
                                                current=current, repo_root=repo_root)
        batches = list(new_batches) + list(_get(ledger, "batches"))

    return ConvBuild(
        model=conv_model,
        batches=batches,
        sources=n_sources,
        conversations=len(all_convs),
        messages=n_messages,
        facts=len(all_pairs),
        rejected=n_rejected,
        rejected_by_reason={k: by_reason[k] for k in sorted(by_reason)},
        skipped=skipped,
        ledger=ledger,
        replaced=replaced,
    )
