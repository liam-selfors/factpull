"""Read a Slack workspace export (.zip) into conversations."""

import importlib.util
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SKIPPED_SUBTYPES = (
    "channel_join",
    "channel_leave",
    "channel_topic",
    "channel_purpose",
    "channel_name",
)


class ChatReadError(Exception):
    pass


_DEP_NAME = "conv_records"


def _load_conv_records(repo_root):
    dep_dir = Path(repo_root) / "gen" / "conv-records"
    if not dep_dir.is_dir():
        for parent in Path(__file__).resolve().parents:
            if parent.name == "gen":
                dep_dir = parent.parent / "gen" / "conv-records"
                break
    dep_file = (dep_dir / "conv_records.py").resolve()
    existing = sys.modules.get(_DEP_NAME)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == dep_file:
            return existing
    spec = importlib.util.spec_from_file_location(_DEP_NAME, str(dep_file))
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = module
    spec.loader.exec_module(module)
    return module


def format_ts(ts):
    seconds = int(float(ts))
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_USER_RE = re.compile(r"<@([^>|]+)(?:\|[^>]*)?>")
_CHANNEL_RE = re.compile(r"<#([^>|]+)\|([^>]*)>")
_LABELLED_RE = re.compile(r"<([^>|]+)\|([^>]*)>")
_BARE_RE = re.compile(r"<([^>]+)>")


def slack_text(text, users):
    text = _USER_RE.sub(lambda m: "@" + users.get(m.group(1), m.group(1)), text)
    text = _CHANNEL_RE.sub(lambda m: "#" + m.group(2), text)
    text = text.replace("<!here>", "@here")
    text = text.replace("<!channel>", "@channel")
    text = text.replace("<!everyone>", "@everyone")
    text = _LABELLED_RE.sub(lambda m: m.group(2), text)
    text = _BARE_RE.sub(lambda m: m.group(1), text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text


def _read_json(zf, name):
    return json.loads(zf.read(name).decode("utf-8"))


def read_slack_export(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    Participant = cr.Participant
    Message = cr.Message
    Conversation = cr.Conversation

    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ChatReadError(f"{path}: not a Slack export")

    with zf:
        names = zf.namelist()
        if "channels.json" not in names:
            raise ChatReadError(f"{path}: not a Slack export")

        # Users -> participant fields, keyed by participant id.
        people = {}
        display = {}
        if "users.json" in names:
            for u in _read_json(zf, "users.json"):
                uid = u["id"]
                profile = u.get("profile") or {}
                display_name = (
                    profile.get("display_name")
                    or u.get("real_name")
                    or u.get("name")
                    or uid
                )
                pid = "slack:" + uid
                people[pid] = {
                    "participant_id": pid,
                    "display_name": display_name,
                    "email": profile.get("email") or None,
                    "handle": u.get("name") or None,
                }
                display[uid] = display_name

        channels = _read_json(zf, "channels.json")

        # First pass: read every kept message.
        records = []  # (record dict)
        conv_order = []  # conversation ids in channel/day order
        conv_titles = {}
        home_of = {}  # message_id -> conversation id, for non-replies
        for ch in channels:
            cid = ch["id"]
            cname = ch["name"]
            prefix = cname + "/"
            day_files = sorted(
                n[len(prefix):]
                for n in names
                if n.startswith(prefix)
                and n.endswith(".json")
                and "/" not in n[len(prefix):]
            )
            for fname in day_files:
                day = fname[: -len(".json")]
                day_conv = f"{cid}/{day}"
                conv_order.append(day_conv)
                conv_titles[day_conv] = f"#{cname} {day}"
                objs = _read_json(zf, prefix + fname)
                for n, obj in enumerate(objs, start=1):
                    if obj.get("type") != "message":
                        continue
                    if obj.get("subtype") in SKIPPED_SUBTYPES:
                        continue
                    ts = obj.get("ts")
                    if not ts:
                        continue
                    message_id = f"{cid}/{ts}"
                    thread_ts = obj.get("thread_ts")
                    reply_to = None
                    if thread_ts and thread_ts != ts:
                        reply_to = f"{cid}/{thread_ts}"
                    else:
                        home_of[message_id] = day_conv
                    if obj.get("user"):
                        sender = "slack:" + obj["user"]
                    elif obj.get("bot_id"):
                        sender = "slack:" + obj["bot_id"]
                    else:
                        sender = "slack:unknown"
                    records.append(
                        {
                            "message_id": message_id,
                            "sender": sender,
                            "sent_at": format_ts(ts),
                            "reply_to": reply_to,
                            "raw_text": obj.get("text", ""),
                            "location": f"{cname}/{fname} message {n}",
                            "ts": float(ts),
                            "day_conv": day_conv,
                        }
                    )

    # Second pass: assign conversations.
    grouped = {conv_id: [] for conv_id in conv_order}
    for rec in records:
        if rec["reply_to"] is None:
            conv_id = rec["day_conv"]
        else:
            conv_id = home_of.get(rec["reply_to"], rec["day_conv"])
        grouped[conv_id].append(rec)

    conversations = []
    for conv_id in conv_order:
        recs = grouped[conv_id]
        if not recs:
            continue
        recs.sort(key=lambda r: r["ts"])
        messages = [
            Message(
                message_id=r["message_id"],
                conversation_id=conv_id,
                sender=r["sender"],
                sent_at=r["sent_at"],
                reply_to=r["reply_to"],
                text=slack_text(r["raw_text"], display),
                location=r["location"],
            )
            for r in recs
        ]
        participants = []
        seen = set()
        for r in recs:
            sender = r["sender"]
            if sender in seen:
                continue
            seen.add(sender)
            if sender in people:
                participants.append(Participant(**people[sender]))
            else:
                participants.append(
                    Participant(
                        participant_id=sender,
                        display_name=sender[len("slack:"):],
                        email=None,
                        handle=None,
                    )
                )
        conversations.append(
            Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title=conv_titles[conv_id],
                started_at=cr.started_at(messages),
                participants=participants,
                messages=messages,
            )
        )
    return conversations
