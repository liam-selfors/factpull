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


_DEP_SLUG = "conv-records"
_DEP_NAME = "conv_records"


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load_conv_records(repo_root):
    d = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    f = os.path.join(d, _DEP_NAME + ".py")
    real = os.path.realpath(f)
    existing = sys.modules.get(_DEP_NAME)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == real:
            return existing
    spec = importlib.util.spec_from_file_location(_DEP_NAME, f)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def format_ts(ts):
    secs = int(str(ts).split(".")[0])
    return datetime.fromtimestamp(secs, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_USER_RE = re.compile(r"<@([^|<>]+)(?:\|[^<>]*)?>")
_CHANNEL_RE = re.compile(r"<#([^|<>]+)\|([^<>]*)>")
_LABEL_RE = re.compile(r"<([^|<>]+)\|([^<>]*)>")
_URL_RE = re.compile(r"<([^<>]+)>")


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


def _user_participant(cr, u):
    uid = u.get("id")
    profile = u.get("profile") or {}
    display = (
        profile.get("display_name")
        or u.get("real_name")
        or u.get("name")
        or uid
    )
    return cr.Participant(
        participant_id="slack:%s" % uid,
        display_name=display,
        email=profile.get("email") or None,
        handle=u.get("name") or None,
    )


def read_slack_export(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    if not zipfile.is_zipfile(path):
        raise ChatReadError("%s is not a Slack export" % path)
    with zipfile.ZipFile(path) as zf:
        names_in_zip = zf.namelist()
        if "channels.json" not in names_in_zip:
            raise ChatReadError("%s is not a Slack export" % path)

        participants = {}
        names = {}
        if "users.json" in names_in_zip:
            for u in json.loads(zf.read("users.json")):
                p = _user_participant(cr, u)
                participants[p.participant_id] = p
                names[u.get("id")] = p.display_name

        day_files = {}
        for n in names_in_zip:
            parts = n.split("/")
            if len(parts) == 2 and parts[1].endswith(".json"):
                day_files.setdefault(parts[0], []).append(parts[1])

        channels = json.loads(zf.read("channels.json"))
        convs = {}  # conv id -> list of (ts float, Message)
        msg_conv = {}
        for ch in channels:
            cid = ch.get("id")
            cname = ch.get("name")
            for fname in sorted(day_files.get(cname, [])):
                day = fname[: -len(".json")]
                own_conv = "%s/%s" % (cid, day)
                objs = json.loads(zf.read("%s/%s" % (cname, fname)))
                for n, obj in enumerate(objs, start=1):
                    if obj.get("type") != "message":
                        continue
                    if obj.get("subtype") in SKIPPED_SUBTYPES:
                        continue
                    ts = obj.get("ts")
                    if not ts:
                        continue
                    message_id = "%s/%s" % (cid, ts)
                    if obj.get("user"):
                        sender = "slack:%s" % obj["user"]
                    elif obj.get("bot_id"):
                        sender = "slack:%s" % obj["bot_id"]
                    else:
                        sender = "slack:unknown"
                    thread_ts = obj.get("thread_ts")
                    reply_to = None
                    conv_id = own_conv
                    if thread_ts is not None and thread_ts != ts:
                        reply_to = "%s/%s" % (cid, thread_ts)
                        conv_id = msg_conv.get(reply_to, own_conv)
                    msg_conv[message_id] = conv_id
                    msg = cr.Message(
                        message_id=message_id,
                        conversation_id=conv_id,
                        sender=sender,
                        sent_at=format_ts(ts),
                        reply_to=reply_to,
                        text=slack_text(obj.get("text", ""), names),
                        location="%s/%s message %d" % (cname, fname, n),
                    )
                    if conv_id not in convs:
                        convs[conv_id] = (cname, [])
                    convs[conv_id][1].append((float(ts), msg))

    result = []
    for conv_id, (cname, items) in convs.items():
        items.sort(key=lambda t: t[0])
        messages = [m for _, m in items]
        conv_participants = []
        seen = set()
        for m in messages:
            s = m.sender
            if s in seen:
                continue
            seen.add(s)
            p = participants.get(s)
            if p is None:
                p = cr.Participant(
                    participant_id=s,
                    display_name=s[len("slack:"):],
                    email=None,
                    handle=None,
                )
            conv_participants.append(p)
        day = conv_id.split("/", 1)[1]
        result.append(
            cr.Conversation(
                conversation_id=conv_id,
                source_id=source_id,
                medium="chat",
                title="#%s %s" % (cname, day),
                started_at=cr.started_at(messages),
                participants=conv_participants,
                messages=messages,
            )
        )
    return result
