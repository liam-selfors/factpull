"""Read a Slack workspace export into conv-records conversations."""

import importlib.util
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone

SKIPPED_SUBTYPES = (
    "channel_join",
    "channel_leave",
    "channel_topic",
    "channel_purpose",
    "channel_name",
)


class ChatReadError(Exception):
    pass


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


def _load_dependency(slug, repo_root):
    mod_name = slug.replace("-", "_")
    rel_dir = os.path.join("gen", slug)
    dep_dir = os.path.join(repo_root, rel_dir)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), rel_dir)
    file_path = os.path.realpath(os.path.join(dep_dir, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


_USER_RE = re.compile(r"<@([^|>]+)(?:\|[^>]*)?>")
_CHANNEL_RE = re.compile(r"<#[^|>]+\|([^>]*)>")
_LABELED_URL_RE = re.compile(r"<[^|>]+\|([^>]*)>")
_URL_RE = re.compile(r"<([^>]+)>")


def slack_text(text, users):
    text = _USER_RE.sub(lambda m: "@" + users.get(m.group(1), m.group(1)), text)
    text = _CHANNEL_RE.sub(lambda m: "#" + m.group(1), text)
    text = text.replace("<!here>", "@here")
    text = text.replace("<!channel>", "@channel")
    text = text.replace("<!everyone>", "@everyone")
    text = _LABELED_URL_RE.sub(lambda m: m.group(1), text)
    text = _URL_RE.sub(lambda m: m.group(1), text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text


def format_ts(ts):
    seconds = int(ts.split(".")[0])
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_slack_export(path, source_id, *, repo_root="."):
    cr = _load_dependency("conv-records", repo_root)
    Participant = cr.Participant
    Message = cr.Message
    Conversation = cr.Conversation

    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ChatReadError(f"{path}: not a Slack export")
    with zf:
        names_in_zip = zf.namelist()
        if "channels.json" not in names_in_zip:
            raise ChatReadError(f"{path}: not a Slack export")

        participants = {}
        if "users.json" in names_in_zip:
            for user in json.loads(zf.read("users.json")):
                uid = user["id"]
                profile = user.get("profile") or {}
                display = (
                    profile.get("display_name")
                    or user.get("real_name")
                    or user.get("name")
                    or uid
                )
                participants["slack:" + uid] = Participant(
                    participant_id="slack:" + uid,
                    display_name=display,
                    email=profile.get("email") or None,
                    handle=user.get("name") or None,
                )
        names = {pid[len("slack:"):]: _get(p, "display_name") for pid, p in participants.items()}

        channels = json.loads(zf.read("channels.json"))

        conv_order = []
        conv_meta = {}
        records = []  # (message, own conv id, ts float)
        by_id = {}

        for channel in channels:
            cid = channel["id"]
            cname = channel["name"]
            prefix = cname + "/"
            day_files = sorted(
                n[len(prefix):]
                for n in names_in_zip
                if n.startswith(prefix) and "/" not in n[len(prefix):] and n.endswith(".json")
            )
            for fname in day_files:
                day = fname[: -len(".json")]
                conv_id = f"{cid}/{day}"
                conv_order.append(conv_id)
                conv_meta[conv_id] = f"#{cname} {day}"
                objects = json.loads(zf.read(prefix + fname))
                for n, obj in enumerate(objects, start=1):
                    if obj.get("type") != "message":
                        continue
                    if obj.get("subtype") in SKIPPED_SUBTYPES:
                        continue
                    ts = obj.get("ts")
                    if ts is None:
                        continue
                    sender_id = obj.get("user") or obj.get("bot_id") or "unknown"
                    thread_ts = obj.get("thread_ts")
                    reply_to = (
                        f"{cid}/{thread_ts}"
                        if thread_ts is not None and thread_ts != ts
                        else None
                    )
                    message_id = f"{cid}/{ts}"
                    msg = Message(
                        message_id=message_id,
                        conversation_id=conv_id,
                        sender="slack:" + sender_id,
                        sent_at=format_ts(ts),
                        reply_to=reply_to,
                        text=slack_text(obj.get("text", ""), names),
                        location=f"{cname}/{fname} message {n}",
                    )
                    rec = [msg, conv_id, float(ts)]
                    records.append(rec)
                    by_id[message_id] = rec

    def resolve(rec):
        reply_to = rec[0].reply_to
        if reply_to is not None and reply_to in by_id and by_id[reply_to] is not rec:
            return resolve(by_id[reply_to])
        return rec[1]

    grouped = {cid: [] for cid in conv_order}
    for rec in records:
        conv_id = resolve(rec)
        rec[0].conversation_id = conv_id
        grouped[conv_id].append(rec)

    result = []
    for conv_id in conv_order:
        recs = grouped[conv_id]
        if not recs:
            continue
        recs.sort(key=lambda r: r[2])
        messages = [r[0] for r in recs]
        conv_participants = []
        seen = set()
        for m in messages:
            sender = m.sender
            if sender in seen:
                continue
            seen.add(sender)
            if sender in participants:
                conv_participants.append(participants[sender])
            else:
                conv_participants.append(
                    Participant(participant_id=sender, display_name=sender[len("slack:"):])
                )
        result.append(
            Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title=conv_meta[conv_id],
                started_at=cr.started_at(messages),
                participants=conv_participants,
                messages=messages,
            )
        )
    return result
