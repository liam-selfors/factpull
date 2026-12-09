"""Chat Reader: reads a Slack workspace export into conversations."""

import importlib.util
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone

SKIPPED_SUBTYPES = ("channel_join", "channel_leave", "channel_topic", "channel_purpose", "channel_name")


class ChatReadError(Exception):
    pass


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load_dep(repo_root, slug):
    mod_name = slug.replace("-", "_")
    rel = os.path.join("gen", slug)
    base = os.path.join(repo_root, rel)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    file_path = os.path.realpath(os.path.join(base, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == file_path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def format_ts(ts: str) -> str:
    seconds = int(ts.split(".")[0])
    return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_USER_RE = re.compile(r"<@([^>|]+)(?:\|[^>]*)?>")
_CHANNEL_RE = re.compile(r"<#([^>|]+)\|([^>]*)>")
_LABEL_LINK_RE = re.compile(r"<([^>|]+)\|([^>]*)>")
_LINK_RE = re.compile(r"<([^>]+)>")


def slack_text(text: str, users: dict) -> str:
    text = _USER_RE.sub(lambda m: "@" + users.get(m.group(1), m.group(1)), text)
    text = _CHANNEL_RE.sub(lambda m: "#" + m.group(2), text)
    text = text.replace("<!here>", "@here")
    text = text.replace("<!channel>", "@channel")
    text = text.replace("<!everyone>", "@everyone")
    text = _LABEL_LINK_RE.sub(lambda m: m.group(2), text)
    text = _LINK_RE.sub(lambda m: m.group(1), text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text


def read_slack_export(path: str, source_id: str, *, repo_root: str = os.getcwd()) -> list:
    cr = _load_dep(repo_root, "conv-records")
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

        user_info = {}
        if "users.json" in names_in_zip:
            for u in json.loads(zf.read("users.json")):
                uid = u["id"]
                profile = u.get("profile") or {}
                display = (
                    profile.get("display_name")
                    or u.get("real_name")
                    or u.get("name")
                    or uid
                )
                user_info["slack:" + uid] = (
                    display,
                    profile.get("email") or None,
                    u.get("name") or None,
                )
        names = {pid[len("slack:"):]: info[0] for pid, info in user_info.items()}

        channels = json.loads(zf.read("channels.json"))

        records = []  # (channel_index, day, ts_float, own_conv, message)
        by_id = {}
        for ch_index, ch in enumerate(channels):
            ch_id = ch["id"]
            ch_name = ch["name"]
            prefix = ch_name + "/"
            day_files = sorted(
                n[len(prefix):]
                for n in names_in_zip
                if n.startswith(prefix)
                and n.endswith(".json")
                and "/" not in n[len(prefix):]
            )
            for file_name in day_files:
                day = file_name[: -len(".json")]
                own_conv = f"{ch_id}/{day}"
                objs = json.loads(zf.read(prefix + file_name))
                for n, obj in enumerate(objs, start=1):
                    if obj.get("type") != "message":
                        continue
                    if obj.get("subtype") in SKIPPED_SUBTYPES:
                        continue
                    ts = obj.get("ts")
                    if not ts:
                        continue
                    if obj.get("user"):
                        sender = "slack:" + obj["user"]
                    elif obj.get("bot_id"):
                        sender = "slack:" + obj["bot_id"]
                    else:
                        sender = "slack:unknown"
                    thread_ts = obj.get("thread_ts")
                    reply_to = f"{ch_id}/{thread_ts}" if thread_ts and thread_ts != ts else None
                    message_id = f"{ch_id}/{ts}"
                    msg = Message(
                        message_id=message_id,
                        conversation_id=own_conv,
                        sender=sender,
                        sent_at=format_ts(ts),
                        reply_to=reply_to,
                        text=slack_text(obj.get("text", ""), names),
                        location=f"{ch_name}/{file_name} message {n}",
                    )
                    rec = [ch_index, day, float(ts), own_conv, msg]
                    records.append(rec)
                    by_id[message_id] = rec

    resolved = {}

    def conv_of(rec, seen=()):
        msg = rec[4]
        mid = msg.message_id
        if mid in resolved:
            return resolved[mid]
        parent = by_id.get(msg.reply_to) if msg.reply_to is not None else None
        if parent is not None and parent is not rec and mid not in seen:
            result = conv_of(parent, seen + (mid,))
        else:
            result = (rec[0], rec[1], rec[3])
        resolved[mid] = result
        return result

    groups = {}
    for rec in records:
        key = conv_of(rec)
        rec[4].conversation_id = key[2]
        groups.setdefault(key, []).append(rec)

    conversations = []
    for key in sorted(groups, key=lambda k: (k[0], k[1])):
        ch_index, day, conv_id = key
        recs = sorted(groups[key], key=lambda r: r[2])
        messages = [r[4] for r in recs]
        participants = []
        seen_senders = set()
        for m in messages:
            if m.sender in seen_senders:
                continue
            seen_senders.add(m.sender)
            if m.sender in user_info:
                display, email, handle = user_info[m.sender]
                participants.append(
                    Participant(participant_id=m.sender, display_name=display, email=email, handle=handle)
                )
            else:
                participants.append(
                    Participant(
                        participant_id=m.sender,
                        display_name=m.sender[len("slack:"):],
                        email=None,
                        handle=None,
                    )
                )
        conversations.append(
            Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title=f"#{channels[ch_index]['name']} {day}",
                started_at=cr.started_at(messages),
                participants=participants,
                messages=messages,
            )
        )
    return conversations
