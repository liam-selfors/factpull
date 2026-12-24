"""Chat Reader: reads a Slack workspace export into conversations."""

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


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    file_path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(file_path):
        return existing
    spec = importlib.util.spec_from_file_location(name, file_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def format_ts(ts):
    seconds = int(ts.split(".")[0])
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_USER_RE = re.compile(r"<@([^|>]+)(?:\|[^>]*)?>")
_CHANNEL_RE = re.compile(r"<#[^|>]+\|([^>]*)>")
_LABEL_RE = re.compile(r"<[^|>]+\|([^>]*)>")
_URL_RE = re.compile(r"<([^>]+)>")


def slack_text(text, users):
    text = _USER_RE.sub(lambda m: "@" + users.get(m.group(1), m.group(1)), text)
    text = _CHANNEL_RE.sub(lambda m: "#" + m.group(1), text)
    text = text.replace("<!here>", "@here")
    text = text.replace("<!channel>", "@channel")
    text = text.replace("<!everyone>", "@everyone")
    text = _LABEL_RE.sub(lambda m: m.group(1), text)
    text = _URL_RE.sub(lambda m: m.group(1), text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text


def read_slack_export(path, source_id, *, repo_root="."):
    records = _load("conv-records", repo_root)
    decoder = _load("text-decoder", repo_root)

    if not zipfile.is_zipfile(path):
        raise ChatReadError(f"{path}: not a Slack export")

    with zipfile.ZipFile(path) as zf:
        names_in_zip = zf.namelist()
        if "channels.json" not in names_in_zip:
            raise ChatReadError(f"{path}: not a Slack export")

        def read_json(member):
            return json.loads(decoder.decode(zf.read(member), path, member))

        users = {}
        if "users.json" in names_in_zip:
            for user in read_json("users.json"):
                uid = user["id"]
                profile = user.get("profile") or {}
                display = (
                    profile.get("display_name")
                    or user.get("real_name")
                    or user.get("name")
                    or uid
                )
                users[uid] = {
                    "participant_id": "slack:" + uid,
                    "display_name": display,
                    "email": profile.get("email") or None,
                    "handle": user.get("name") or None,
                }
        names = {uid: info["display_name"] for uid, info in users.items()}

        channels = read_json("channels.json")

        conv_order = []  # (conversation_id, title)
        entries = []  # dicts describing kept messages, in read order
        for channel in channels:
            cid = channel["id"]
            cname = channel["name"]
            prefix = cname + "/"
            day_files = sorted(
                n[len(prefix):]
                for n in names_in_zip
                if n.startswith(prefix)
                and n.endswith(".json")
                and "/" not in n[len(prefix):]
            )
            for file_name in day_files:
                day = file_name[: -len(".json")]
                day_conv = f"{cid}/{day}"
                conv_order.append((day_conv, f"#{cname} {day}"))
                objects = read_json(prefix + file_name)
                for n, obj in enumerate(objects, start=1):
                    if obj.get("type") != "message":
                        continue
                    if obj.get("subtype") in SKIPPED_SUBTYPES:
                        continue
                    ts = obj.get("ts")
                    if ts is None:
                        continue
                    if obj.get("user"):
                        sender = "slack:" + obj["user"]
                    elif obj.get("bot_id"):
                        sender = "slack:" + obj["bot_id"]
                    else:
                        sender = "slack:unknown"
                    thread_ts = obj.get("thread_ts")
                    reply_to = (
                        f"{cid}/{thread_ts}"
                        if thread_ts is not None and thread_ts != ts
                        else None
                    )
                    entries.append(
                        {
                            "message_id": f"{cid}/{ts}",
                            "ts": ts,
                            "sender": sender,
                            "sent_at": format_ts(ts),
                            "reply_to": reply_to,
                            "text": slack_text(obj.get("text", ""), names),
                            "location": f"{cname}/{file_name} message {n}",
                            "day_conv": day_conv,
                        }
                    )

    conv_of = {}
    for e in entries:
        if e["reply_to"] is None:
            e["conv"] = e["day_conv"]
            conv_of[e["message_id"]] = e["conv"]
    for e in entries:
        if e["reply_to"] is not None:
            e["conv"] = conv_of.get(e["reply_to"], e["day_conv"])
            conv_of[e["message_id"]] = e["conv"]

    grouped = {}
    for e in entries:
        grouped.setdefault(e["conv"], []).append(e)

    conversations = []
    for conv_id, title in conv_order:
        group = grouped.get(conv_id)
        if not group:
            continue
        group = sorted(group, key=lambda e: float(e["ts"]))
        messages = [
            records.Message(
                message_id=e["message_id"],
                conversation_id=conv_id,
                sender=e["sender"],
                sent_at=e["sent_at"],
                reply_to=e["reply_to"],
                text=e["text"],
                location=e["location"],
            )
            for e in group
        ]
        participants = []
        seen = set()
        for e in group:
            sender = e["sender"]
            if sender in seen:
                continue
            seen.add(sender)
            uid = sender[len("slack:"):]
            info = users.get(uid)
            if info is not None:
                participants.append(records.Participant(**info))
            else:
                participants.append(
                    records.Participant(
                        participant_id=sender,
                        display_name=uid,
                        email=None,
                        handle=None,
                    )
                )
        conversations.append(
            records.Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title=title,
                started_at=records.started_at(messages),
                participants=participants,
                messages=messages,
            )
        )
    return conversations
