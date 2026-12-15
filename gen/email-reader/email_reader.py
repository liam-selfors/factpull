"""Email Reader: reads .eml files and .mbox mailboxes into conversations."""

import email
import email.policy
import email.utils
import importlib.util
import mailbox
import os
import re
import sys
from datetime import timezone
from html.parser import HTMLParser

__all__ = ["read_email", "clean_body", "html_to_text", "EmailReadError"]


class EmailReadError(Exception):
    """Raised when a file is not an email file or cannot be read."""


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load_conv_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    dep_file = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == dep_file:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, dep_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


# ---------------------------------------------------------------------------
# clean_body
# ---------------------------------------------------------------------------

_WROTE_RE = re.compile(r"On .+ wrote:")
_RULE_RE = re.compile(r"[-_]{10,}")


def clean_body(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        if (
            line == "-- "
            or line == "--"
            or _WROTE_RE.fullmatch(stripped)
            or stripped.startswith("-----Original Message-----")
            or stripped.startswith("----- Forwarded by")
            or _RULE_RE.fullmatch(stripped)
        ):
            lines = lines[:i]
            break
        if line.lstrip(" ").startswith("To:\t"):
            cut = i
            dropped = 0
            while dropped < 2 and cut > 0 and lines[cut - 1].strip() != "":
                cut -= 1
                dropped += 1
            lines = lines[:cut]
            break
    lines = [ln.rstrip() for ln in lines if not ln.lstrip().startswith(">")]
    result = "\n".join(lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


# ---------------------------------------------------------------------------
# html_to_text
# ---------------------------------------------------------------------------

_BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_TAGS = {"script", "style"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self.skip += 1
        elif tag == "br" or tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            if self.skip > 0:
                self.skip -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip == 0:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\u00a0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# read_email
# ---------------------------------------------------------------------------

_PREFIX_RE = re.compile(r"^(?:(?:re|fwd|fw): *)+", re.IGNORECASE)


def _header(msg, name):
    value = msg.get(name)
    if value is None:
        return None
    return str(value)


def _addresses(msg, name):
    values = [str(v) for v in (msg.get_all(name) or [])]
    return [(n, a.lower()) for n, a in email.utils.getaddresses(values) if a]


def _clean_subject(subject):
    return _PREFIX_RE.sub("", subject).strip()


def _sent_at(msg):
    raw = _header(msg, "Date")
    if raw is None:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _body_text(msg):
    part = msg.get_body(preferencelist=("plain",))
    if part is not None:
        return clean_body(part.get_content())
    part = msg.get_body(preferencelist=("html",))
    if part is not None:
        return clean_body(html_to_text(part.get_content()))
    return ""


def _clean_x_from(value):
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"@.*", "", value, flags=re.DOTALL)
    value = value.replace('"', "").strip()
    if value.count(",") == 1:
        left, right = value.split(",")
        value = f"{right.strip()} {left.strip()}"
    return value


def _parse_eml(path):
    with open(path, "rb") as f:
        data = f.read()
    return [email.message_from_bytes(data, policy=email.policy.default)]


def _parse_mbox(path):
    box = mailbox.mbox(
        path,
        factory=lambda f: email.message_from_binary_file(f, policy=email.policy.default),
        create=False,
    )
    try:
        return [box[key] for key in box.keys()]
    finally:
        box.close()


def _sort_key(sent_at):
    return (sent_at is None, sent_at or "")


def read_email(path: str, source_id: str, *, repo_root: str = ".") -> list:
    cr = _load_conv_records(repo_root)

    ext = os.path.splitext(path)[1].lower()
    if ext == ".eml":
        parser = _parse_eml
    elif ext == ".mbox":
        parser = _parse_mbox
    else:
        raise EmailReadError(f"not an email file: {path}")
    try:
        raw_messages = parser(path)
    except (OSError, mailbox.Error) as exc:
        raise EmailReadError(f"cannot read {path}: {exc}") from exc

    infos = []
    for n, msg in enumerate(raw_messages, start=1):
        mid = (_header(msg, "Message-ID") or "").strip()
        if not mid:
            mid = f"{source_id}#{n}"
        in_reply_to = (_header(msg, "In-Reply-To") or "").strip()
        refs = (_header(msg, "References") or "").split()
        reply_to = in_reply_to or (refs[-1] if refs else None)
        root = refs[0] if refs else (in_reply_to or None)
        subject = _header(msg, "Subject")
        from_addrs = _addresses(msg, "From")
        infos.append({
            "n": n,
            "message_id": mid,
            "reply_to": reply_to,
            "root": root,
            "subject": subject,
            "from": from_addrs,
            "to": _addresses(msg, "To"),
            "cc": _addresses(msg, "Cc"),
            "x_from": _header(msg, "X-From"),
            "sender": from_addrs[0][1] if from_addrs else "",
            "sent_at": _sent_at(msg),
            "text": _body_text(msg),
        })

    # Subject threading for messages with neither References nor In-Reply-To.
    by_key = {}
    for info in infos:
        if info["root"] is None:
            subject = info["subject"] or ""
            key = " ".join(_clean_subject(subject).split()).lower()
            if key:
                by_key.setdefault(key, []).append(info)
            else:
                info["root"] = info["message_id"]
    for group in by_key.values():
        first = sorted(group, key=lambda i: _sort_key(i["sent_at"]))[0]
        for info in group:
            info["root"] = first["message_id"]

    groups = {}
    for info in infos:
        groups.setdefault(info["root"], []).append(info)

    conversations = []
    for root, group in groups.items():
        subject = group[0]["subject"]
        title = None if subject is None or not subject.strip() else _clean_subject(subject)
        ordered = sorted(group, key=lambda i: _sort_key(i["sent_at"]))

        order = []
        names = {}
        senders = set()
        for info in ordered:
            senders.add(info["sender"])
            for name, addr in info["from"] + info["to"] + info["cc"]:
                if addr not in names:
                    order.append(addr)
                    names[addr] = ""
                if not names[addr] and name:
                    names[addr] = name
        participants = []
        for addr in order:
            display = names[addr]
            if not display and addr in senders:
                first_from = next(i for i in ordered if i["sender"] == addr)
                if first_from["x_from"] is not None:
                    display = _clean_x_from(first_from["x_from"])
            participants.append(cr.Participant(
                participant_id=addr,
                display_name=display or addr,
                email=addr,
                handle=None,
            ))

        messages = [
            cr.Message(
                message_id=info["message_id"],
                conversation_id=root,
                sender=info["sender"],
                sent_at=info["sent_at"],
                reply_to=info["reply_to"],
                text=info["text"],
                location=f"message {info['n']}",
            )
            for info in ordered
        ]
        conversations.append(cr.Conversation(
            conversation_id=root,
            source_id=source_id,
            medium="email",
            title=title,
            started_at=cr.started_at(messages),
            participants=participants,
            messages=messages,
        ))
    return conversations
