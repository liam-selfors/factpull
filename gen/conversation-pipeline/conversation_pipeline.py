"""Conversation pipeline: reads, chunks, extracts and models every conversation source."""

import collections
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
_SPACE = re.compile(r"\s+")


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
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == path:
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


def _fields(obj):
    return obj if isinstance(obj, dict) else vars(obj)


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        object.__setattr__(obj, name, value)


def _clean(obj):
    count = 0
    for name, value in list(_fields(obj).items()):
        if isinstance(value, str):
            fixed, n = _SURROGATE.subn("\ufffd", value)
            if n:
                _set(obj, name, fixed)
                count += n
    return count


def _clean_source(source_id, conversations, replaced):
    count = 0
    first = None
    for conv in conversations:
        count += _clean(conv)
        for participant in _get(conv, "participants"):
            count += _clean(participant)
        for message in _get(conv, "messages"):
            n = _clean(message)
            if n and first is None:
                first = message
            count += n
    if count:
        replaced.append([source_id, count, None if first is None else _get(first, "location")])


def _pass_dir(cache_dir, p):
    if p == 1 or cache_dir is None:
        return cache_dir
    return os.path.join(cache_dir, f"pass-{p}")


def _fold(text):
    return _SPACE.sub(" ", text).casefold()


def _batch_rows(batches, entity):
    rows = []
    for b in batches:
        if _get(b, "entity") == entity:
            cols = list(_get(b, "columns"))
            rows.extend(dict(zip(cols, row)) for row in _get(b, "rows"))
    return rows


def _correction_at(fact_corrections, ei, pos):
    if ei < len(fact_corrections) and pos < len(fact_corrections[ei]):
        return fact_corrections[ei][pos]
    return None


def build_conversations(sources, *, model, cache_dir=None, max_chars=6000, min_confidence=0.5,
                        reserved=(), call=None, passes=1, ledger_dir=None, now=None, tables=(),
                        repo_root="."):
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    chunker = _load("conv-chunker", repo_root)
    conv_sources = sorted((s for s in sources if is_conversation_source(s)), key=lambda s: s.source_id)
    extractor = None
    version = None
    if model is not None:
        extractor = _load("fact-extractor", repo_root)
        version = prompt_version(repo_root)

    all_convs = []
    pairs = []
    refs = []
    extractions = []
    skipped = []
    replaced = []
    texts = {}
    said = {}
    read_ids = set()
    rejections = []
    n_sources = 0
    n_messages = 0
    n_facts = 0

    for source in conv_sources:
        sid = source.source_id
        try:
            convs = _read(MEDIA_TYPES[source.media_type], source.path, sid, cache_dir, repo_root)
        except Exception as error:
            skipped.append([sid, str(error)])
            continue
        _clean_source(sid, convs, replaced)
        n_sources += 1
        read_ids.add(sid)
        all_convs.extend(convs)
        joined = []
        for conv in convs:
            started = _get(conv, "started_at")
            for message in _get(conv, "messages"):
                mid = _get(message, "message_id")
                text = _get(message, "text")
                texts[(sid, mid)] = text
                joined.append(text)
                n_messages += 1
                at = _get(message, "sent_at")
                if at is None:
                    at = started
                if at is not None:
                    said.setdefault(sid, {})[mid] = [at, "time", _get(message, "sender")]
        texts[(sid, None)] = "\n".join(joined)

        if model is None:
            continue

        layout = 2
        if cache_dir is not None:
            _, k1 = chunker.chunk_conversations(convs, max_chars=max_chars, layout=1, repo_root=repo_root)
            if all(extractor.is_cached(k1, model=model, cache_dir=_pass_dir(cache_dir, p), repo_root=repo_root)
                   for p in range(1, passes + 1)):
                layout = 1
        _, chunks = chunker.chunk_conversations(convs, max_chars=max_chars, layout=layout,
                                                repo_root=repo_root)
        _, spans = chunker.render(convs, layout=layout)

        for p in range(1, passes + 1):
            kw = {"model": model, "cache_dir": _pass_dir(cache_dir, p),
                  "min_confidence": min_confidence, "repo_root": repo_root}
            if call is not None:
                kw["call"] = call
            result = extractor.extract(chunks, **kw)
            facts = list(_get(result, "facts"))
            rejected = list(_get(result, "rejected"))
            facts = facts + list(extractor.link_supersedes(facts, **kw))
            pass_pairs = [(f, chunker.message_at(spans, _get(_get(_get(f, "evidence"), "location"), "start")))
                          for f in facts]
            if p == 1:
                refs.extend((len(extractions), i) for i in range(len(pass_pairs)))
                pairs.extend(pass_pairs)
                n_facts += len(facts)
                rejections.extend(rejected)
            extractions.append({"source_id": sid, "pass_no": p, "prompt_version": version,
                                "facts": [[dataclasses.asdict(f), mid] for f, mid in pass_pairs]})

    added = []
    lp = None
    model_reserved = list(reserved)
    if ledger_dir is not None:
        lp = _load("ledger-pipeline", repo_root)
        model_reserved += list(lp.LEDGER_TABLES)
        cl = _load("correction-ledger", repo_root)
        for rec in cl.in_force(cl.read(ledger_dir)):
            target = _get(rec, "target")
            if _get(rec, "verb") != "missing" or _get(target, "source_id") not in read_ids:
                continue
            tsid = _get(target, "source_id")
            tmid = _get(target, "message_id")
            hay = texts.get((tsid, tmid), texts.get((tsid, None)))
            if _fold(_get(target, "quote")) not in _fold(hay):
                continue
            fp = _load("fp-records", repo_root)
            fact = fp.Fact(kind="attribute", entity_type=_get(target, "entity_type"),
                           entity_name=_get(target, "entity_name"), attribute=_get(target, "attribute"),
                           value=_get(rec, "value"), value_type="string", target_type=None,
                           target_name=None, relation=None,
                           evidence=fp.Evidence(source_id=tsid, location=fp.Location(),
                                                quote=_get(target, "quote"), confidence=1.0))
            added.append((fact, tmid, rec))

    all_pairs = pairs + [(f, mid) for f, mid, _ in added]
    modeler = _load("conv-modeler", repo_root)
    conv_model, batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                      repo_root=repo_root)
    batches = list(batches)

    ledger = None
    if ledger_dir is not None:
        hashes = {s.source_id: s.content_hash for s in conv_sources}
        type_names = [_get(et, "name") for et in _get(conv_model, "entity_types")]

        def correct(led):
            return cl.apply(led, hashes, cl.read(ledger_dir), texts=texts, repo_root=repo_root)

        kw = {"ledger_dir": ledger_dir, "model_name": model, "now": now,
              "reserved": list(reserved) + type_names, "match_model": model, "cache_dir": cache_dir,
              "participants": _batch_rows(batches, "participant"),
              "entities": _batch_rows(batches, "entity"), "tables": tables, "said": said,
              "correct": correct, "repo_root": repo_root}
        if call is not None:
            kw["call"] = call
        ledger = lp.record_and_detect(extractions, hashes, **kw)
        ledger_model = _get(ledger, "model")
        ledger_batches = list(_get(ledger, "batches"))
        _get(conv_model, "entity_types").extend(_get(ledger_model, "entity_types"))
        _get(conv_model, "relationships").extend(_get(ledger_model, "relationships"))

        cur = _get(ledger, "current")
        claims = _get(ledger, "fact_claims")
        fact_corrections = _get(ledger, "fact_corrections")
        obs = {}
        for row in _batch_rows(ledger_batches, "observation"):
            obs[row["observation_id"]] = row["claim_key"]
        current = []
        for ei, pos in refs:
            ck = claims[ei][pos]
            current.append([ck, *cur[ck], _correction_at(fact_corrections, ei, pos)] if ck in cur else None)
        for _, _, rec in added:
            cid = _get(rec, "correction_id")
            k = obs.get("correction:" + cid)
            current.append([k, *cur[k], {"correction_id": cid, "actor": _get(rec, "actor"),
                                         "at": _get(rec, "at"), "value": _get(rec, "value"),
                                         "added": True}] if k in cur else None)
        _, new_batches = modeler.model_conversations(all_convs, all_pairs, reserved=model_reserved,
                                                     current=current, repo_root=repo_root)
        batches = list(new_batches) + ledger_batches

    reasons = collections.Counter(_get(r, "reason") for r in rejections)
    return ConvBuild(model=conv_model, batches=batches, sources=n_sources, conversations=len(all_convs),
                     messages=n_messages, facts=n_facts, rejected=len(rejections),
                     rejected_by_reason=dict(sorted(reasons.items())), skipped=skipped, ledger=ledger,
                     replaced=replaced)
