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

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"


class ChatReadError(Exception):
    pass


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name)


def _tool_root():
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if d.name == "gen":
            return d.parent
    return None


def _load_conv_records(repo_root):
    dep_dir = Path(repo_root) / "gen" / _DEP_SLUG
    if not dep_dir.is_dir():
        dep_dir = _tool_root() / "gen" / _DEP_SLUG
    file = (dep_dir / (_DEP_MODULE + ".py")).resolve()
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, str(file))
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


_USER_RE = re.compile(r"<@([^<>|]+)(?:\|[^<>]*)?>")
_CHANNEL_RE = re.compile(r"<#([^<>|]+)\|([^<>]*)>")
_LABEL_RE = re.compile(r"<([^<>|]+)\|([^<>]*)>")
_URL_RE = re.compile(r"<([^<>|]+)>")


def slack_text(text, users):
    text = _USER_RE.sub(lambda m: "@" + users.get(m.group(1), m.group(1)), text)
    text = _CHANNEL_RE.sub(lambda m: "#" + m.group(2), text)
    text = text.replace("<!here>", "@here")
    text = text.replace("<!channel>", "@channel")
    text = text.replace("<!everyone>", "@everyone")
    text = _LABEL_RE.sub(lambda m: m.group(2), text)
    text = _URL_RE.sub(lambda m: m.group(1), text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text


def format_ts(ts):
    seconds = int(ts.split(".")[0])
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(zf, name):
    return json.loads(zf.read(name).decode("utf-8", errors="surrogateescape"))


def read_slack_export(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    Participant = _get(cr, "Participant")
    Message = _get(cr, "Message")
    Conversation = _get(cr, "Conversation")
    started_at = _get(cr, "started_at")

    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ChatReadError(f"{path}: not a Slack export")

    with zf:
        names = zf.namelist()
        if "channels.json" not in names:
            raise ChatReadError(f"{path}: not a Slack export")

        users = {}
        if "users.json" in names:
            for u in _read_json(zf, "users.json"):
                uid = u["id"]
                profile = u.get("profile") or {}
                display = uid
                for cand in (profile.get("display_name"), u.get("real_name"), u.get("name")):
                    if cand:
                        display = cand
                        break
                users[uid] = {
                    "display_name": display,
                    "email": profile.get("email") or None,
                    "handle": u.get("name") or None,
                }
        user_names = {uid: info["display_name"] for uid, info in users.items()}

        folders = {}
        for name in names:
            parts = name.split("/")
            if len(parts) == 2 and parts[1].endswith(".json"):
                folders.setdefault(parts[0], []).append(parts[1])

        channels = _read_json(zf, "channels.json")

        # Pass 1: read every kept message.
        records = []  # dicts in read order
        by_id = {}
        conv_order = {}  # conversation id -> sort key
        for ch_index, ch in enumerate(channels):
            cid = ch["id"]
            cname = ch["name"]
            for fname in sorted(folders.get(cname, [])):
                day = fname[: -len(".json")]
                day_conv = f"{cid}/{day}"
                conv_order[day_conv] = (ch_index, day)
                for n, obj in enumerate(_read_json(zf, f"{cname}/{fname}"), start=1):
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
                    reply_to = f"{cid}/{thread_ts}" if thread_ts is not None and thread_ts != ts else None
                    rec = {
                        "message_id": f"{cid}/{ts}",
                        "ts": ts,
                        "sender": sender,
                        "reply_to": reply_to,
                        "text": slack_text(obj.get("text", ""), user_names),
                        "location": f"{cname}/{fname} message {n}",
                        "day_conv": day_conv,
                    }
                    records.append(rec)
                    by_id[rec["message_id"]] = rec

    # Pass 2: assign conversations.
    def resolve(rec):
        seen = set()
        while rec["reply_to"] is not None and rec["reply_to"] in by_id and id(rec) not in seen:
            seen.add(id(rec))
            rec = by_id[rec["reply_to"]]
        return rec["day_conv"]

    grouped = {}
    for rec in records:
        grouped.setdefault(resolve(rec), []).append(rec)

    conversations = []
    for conv_id in sorted(grouped, key=lambda k: conv_order[k]):
        recs = sorted(grouped[conv_id], key=lambda r: float(r["ts"]))
        messages = [
            Message(
                message_id=r["message_id"],
                conversation_id=conv_id,
                sender=r["sender"],
                sent_at=format_ts(r["ts"]),
                reply_to=r["reply_to"],
                text=r["text"],
                location=r["location"],
            )
            for r in recs
        ]
        participants = []
        seen_senders = set()
        for r in recs:
            sender = r["sender"]
            if sender in seen_senders:
                continue
            seen_senders.add(sender)
            uid = sender[len("slack:"):]
            info = users.get(uid)
            if info is not None:
                participants.append(
                    Participant(
                        participant_id=sender,
                        display_name=info["display_name"],
                        email=info["email"],
                        handle=info["handle"],
                    )
                )
            else:
                participants.append(
                    Participant(participant_id=sender, display_name=uid, email=None, handle=None)
                )
        ch_index, day = conv_order[conv_id]
        cname = channels[ch_index]["name"]
        conversations.append(
            Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title=f"#{cname} {day}",
                started_at=started_at(messages),
                participants=participants,
                messages=messages,
            )
        )
    return conversations
