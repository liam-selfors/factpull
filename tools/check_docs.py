#!/usr/bin/env python3
"""check_docs.py: check that the documentation matches the repository.

HAND-AUTHORED REPO TOOL, standard library only. The same file is used in
several repositories; what differs between them lives in
tools/check_docs.toml next to it.

    python tools/check_docs.py                 # the documentation checks
    python tools/check_docs.py --pr origin/main [--event FILE | --body-file FILE]

Without --pr it fails when:

- a relative link or anchor in a tracked Markdown file is broken;
- a README shown on PyPI has a relative link (PyPI can't follow them);
- a command of the program is missing from the README, or the README names
  a command that doesn't exist (the commands are read from the program's
  own --help, never from a typed list);
- a component is missing from the decomposition table, or listed there but
  not built.

It never uses the network.

With --pr BASE it checks a pull request instead: when the pull request
changes something users see (the paths under [pr] visible) and changes no
documentation (the paths under [pr] docs: the README, docs/ and guides,
never the CHANGELOG, since nearly every change adds a line there), it
fails unless the pull request description has a line

    Docs: not needed because <a real reason>

The description is read from the GitHub event payload (GITHUB_EVENT_PATH,
or --event), or from --body-file, and is only ever treated as text.
A dependency-only pull request is left alone; a release changes only the
version and the CHANGELOG, which are not visible, so it passes as it is.

Exit status: 0 when everything holds, 1 when a check fails, 2 for a bad
or missing setting (including a missing tools/check_docs.toml, or --pr
without a [pr] visible list) or a bad argument.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
import unicodedata
from pathlib import Path

SETTINGS = "tools/check_docs.toml"
PLACEHOLDERS = {"", "...", "…", "<reason>", "reason", "n/a", "na", "none", "-", "tbd", "todo"}
MIN_REASON_WORDS = 3
DOCS_LINE = re.compile(r"^[ \t>*-]*docs:[ \t]*not needed because\b(.*)$", re.IGNORECASE | re.MULTILINE)


class SettingsError(Exception):
    pass


# --- Files -------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SettingsError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def _glob_regex(pattern: str) -> re.Pattern:
    """A path pattern: `*` within one folder, `**` across folders, `?` one character."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append(r"(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(r".*")
            i += 2
        elif pattern[i] == "*":
            out.append(r"[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append(r"[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    body = "".join(out)
    if pattern.endswith("/"):
        body += ".*"
    return re.compile(body + r"\Z")


def matches(path: str, patterns) -> bool:
    return any(_glob_regex(p).match(path) for p in patterns)


def tracked_markdown(root: Path, exclude) -> list[str]:
    files = _git(root, "ls-files", "-z", "--", "*.md").split("\0")
    return sorted(f for f in files if f and not matches(f, exclude) and (root / f).is_file())


# --- Markdown ----------------------------------------------------------------

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_INLINE_CODE = re.compile(r"(`+)(?:(?!\1).)+?\1")
_LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)")
_REFDEF = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t#]*$")
_HTML_ID = re.compile(r"<[^>]+\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_HTML_HREF = re.compile(r"<a\s[^>]*\bhref\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)


def _prose_lines(text: str):
    """(line number, line) outside fenced code, with inline code blanked."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        m = _FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        yield number, _INLINE_CODE.sub(lambda c: " " * len(c.group(0)), line)


def links(text: str):
    """(line number, target) of every link in a Markdown text."""
    for number, line in _prose_lines(text):
        for m in _LINK.finditer(line):
            yield number, m.group(1).strip("<>")
        m = _REFDEF.match(line)
        if m:
            yield number, m.group(1).strip("<>")
        for m in _HTML_HREF.finditer(line):
            yield number, m.group(1)


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    text = re.sub(r"<[^>]+>", "", heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "").lower()
    out = []
    for ch in text:
        if ch in " -":
            out.append("-")
        elif ch == "_" or ch.isalnum() or unicodedata.category(ch) in ("Mn", "Nd"):
            out.append(ch)
    return "".join(out)


def anchors(text: str) -> set[str]:
    found, seen = set(), {}
    for _, line in _prose_lines(text):
        m = _HEADING.match(line)
        if m:
            base = slug(m.group(2))
            n = seen.get(base, 0)
            seen[base] = n + 1
            found.add(base if n == 0 else f"{base}-{n}")
        for m in _HTML_ID.finditer(line):
            found.add(m.group(1))
    return found


def _external(target: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)) or target.startswith("//")


def check_links(root: Path, files, pypi_readmes) -> list[str]:
    problems, cache = [], {}

    def anchors_of(path: Path):
        if path not in cache:
            cache[path] = anchors(path.read_text(encoding="utf-8", errors="replace"))
        return cache[path]

    for name in files:
        path = root / name
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, target in links(text):
            where = f"{name}:{number}"
            if _external(target):
                continue
            if name in pypi_readmes and not target.startswith("#"):
                problems.append(f"{where}: {target} is a relative link in a README shown on PyPI; use a full https:// link")
                continue
            file_part, _, anchor = target.partition("#")
            file_part = file_part.split("?", 1)[0]
            if file_part:
                if file_part.startswith("/"):
                    dest = root / file_part.lstrip("/")
                else:
                    dest = (path.parent / file_part)
                try:
                    dest.resolve().relative_to(root.resolve())
                except ValueError:
                    problems.append(f"{where}: {target} points outside the repository")
                    continue
                if not dest.exists():
                    problems.append(f"{where}: {target} does not exist")
                    continue
            else:
                dest = path
            if anchor and dest.is_file() and dest.suffix.lower() == ".md":
                if anchor not in anchors_of(dest) and anchor.lower() not in anchors_of(dest):
                    problems.append(f"{where}: {target}: no heading or id makes the anchor #{anchor}")
    return problems


# --- Commands ----------------------------------------------------------------

_CHOICES = re.compile(r"\{([a-zA-Z0-9_,-]+)\}")
_LISTED = re.compile(r"^ {2,4}([a-z][a-z0-9-]*(?: [a-z][a-z0-9-]*)*)(?: {2,}\S| *$)")


def _help(argv, cwd=None) -> str:
    result = subprocess.run(argv, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL, cwd=cwd)
    return result.stdout + result.stderr


def subcommands(help_text: str) -> list[tuple[str, ...]]:
    """The commands a help text offers, as word tuples.

    Two forms are understood: argparse's `{a,b,c}` in the usage, and a
    list of indented `verb words   description` lines after a usage line
    that has no `{...}`.
    """
    usage = help_text.split("\n\n", 1)[0]
    found = []
    for m in _CHOICES.finditer(usage):
        if re.search(r"-[\w-]+[ =]$", usage[: m.start()]):
            continue  # an option's values, such as --format {text,json}
        for name in m.group(1).split(","):
            if name and (name,) not in found:
                found.append((name,))
    if found:
        return found
    lines = help_text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.lower().startswith("usage")), None)
    if start is None:
        return []
    for line in lines[start + 1:]:
        if not line.strip():
            if found:
                break
            continue
        m = _LISTED.match(line)
        if m is None:
            if found:
                break
            continue
        words = tuple(m.group(1).split())
        if words not in found:
            found.append(words)
    return found


def program_commands(argv, depth: int = 3, cwd=None) -> list[tuple[str, ...]]:
    """Every command path the program offers, read from its --help."""
    paths = []

    def walk(prefix):
        for words in subcommands(_help([*argv, *prefix, "--help"], cwd)):
            path = words if words[: len(prefix)] == prefix and len(words) > len(prefix) else (*prefix, *words)
            if path in paths:
                continue
            paths.append(path)
            if len(path) < depth:
                walk(path)

    walk(())
    return paths


def readme_commands(text: str, program: str) -> set[tuple[str, ...]]:
    """Every `program word word...` in the README's code, as word tuples."""
    code = []
    fence = None
    for line in text.splitlines():
        m = _FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0]:
                fence = None
            else:
                code.append(line)
            continue
        if m:
            fence = m.group(1)
            continue
        code.extend(x.group(0).strip("`") for x in _INLINE_CODE.finditer(line))
    found = set()
    pattern = re.compile(rf"(?:^|[\s$(]){re.escape(program)}((?:\s+[a-z][a-z0-9-]*)+)")
    for chunk in code:
        for m in pattern.finditer(chunk):
            words = tuple(m.group(1).split())
            if words:
                found.add(words)
    return found


def check_commands(root: Path, settings: dict) -> list[str]:
    problems = []
    for entry in settings.get("commands", []):
        program = entry["program"]
        argv = entry.get("help", [program])
        readme = entry.get("readme", "README.md")
        known = program_commands(argv, depth=int(entry.get("depth", 3)), cwd=root)
        if not known:
            problems.append(f"{program}: no commands could be read from `{' '.join(argv)} --help`")
            continue
        text = (root / readme).read_text(encoding="utf-8")
        named = readme_commands(text, program)
        if entry.get("all_listed", True):
            ignore = {tuple(c.split()) for c in entry.get("not_listed", [])}
            tops = {p for p in known if len(p) == 1}
            leaves = {p for p in known if not any(q[: len(p)] == p and q != p for q in known)}
            for path in sorted(tops | leaves):
                if path in ignore:
                    continue
                if not any(n[: len(path)] == path for n in named):
                    problems.append(f"{readme}: `{program} {' '.join(path)}` is a command but the README doesn't mention it")
        if entry.get("all_exist", True):
            for words in sorted(named):
                # The longest prefix that names a command; the rest are arguments.
                if not any(words[: len(p)] == p for p in known) and words[0] not in entry.get("arguments", []):
                    problems.append(f"{readme}: `{program} {' '.join(words)}` names a command that doesn't exist")
    return problems


# --- Components --------------------------------------------------------------


def check_components(root: Path, settings: dict) -> list[str]:
    conf = settings.get("decomposition")
    if not conf:
        return []
    table = conf["table"]
    text = (root / table).read_text(encoding="utf-8")
    pattern = re.compile(conf.get("pattern", r"`([a-z0-9][a-z0-9-]*)`"))
    planned_headings = {h.strip().lower() for h in conf.get("planned_headings", [])}
    listed, planned = [], []
    in_planned = False
    for _, line in _prose_lines_raw(text):
        heading = _HEADING.match(line)
        if heading:
            in_planned = heading.group(2).strip().lower() in planned_headings
            continue
        if line.lstrip().startswith("|"):
            for m in pattern.finditer(line):
                name = m.group(1)
                if name.startswith("comp-"):
                    name = name[5:]
                target = planned if in_planned else listed
                if name not in target:
                    target.append(name)
    specs = root / conf.get("components", "specs/components")
    specified = sorted(p.name for p in specs.iterdir() if (p / "component.md").is_file())
    built_dir = root / conf.get("built", "gen")
    built_name = conf.get("built", "gen")
    problems = []
    for name in specified:
        if name not in listed and name not in planned:
            problems.append(f"{table}: the component {name} is missing from the table")
    for name in listed:
        if name not in specified:
            problems.append(f"{table}: lists {name}, which has no specs/components/{name}/component.md")
        elif not (built_dir / name).is_dir():
            problems.append(f"{table}: lists {name}, which is not built ({built_name}/{name} is missing)")
    for name in planned:
        if (built_dir / name).is_dir():
            problems.append(f"{table}: {name} is listed as planned but is built ({built_name}/{name}); move it to the main table")
    return problems


def _prose_lines_raw(text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        m = _FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0]:
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        yield number, line


# --- Pull requests -----------------------------------------------------------


def docs_reason(body: str):
    """The reason given on a `Docs: not needed because ...` line, or None."""
    m = None
    for m in DOCS_LINE.finditer(body or ""):
        pass
    if m is None:
        return None
    return m.group(1).strip().rstrip(".").strip()


def reason_is_real(reason: str, placeholder: str = "") -> bool:
    text = reason.strip().strip("<>[]()").strip()
    if text.lower() in PLACEHOLDERS or (placeholder and text.lower() == placeholder.lower().strip("<>[]() .")):
        return False
    if re.fullmatch(r"[.…\s_-]*", text):
        return False
    return len(re.findall(r"[A-Za-z0-9']+", text)) >= MIN_REASON_WORDS


def check_pr(root: Path, settings: dict, base: str, body: str, head_ref: str = "", title: str = "") -> list[str]:
    conf = settings.get("pr", {})
    changed = [f for f in _git(root, "diff", "--name-only", f"{base}...HEAD").splitlines() if f]
    if not changed:
        return []
    if not conf.get("visible"):
        raise SettingsError(f"{SETTINGS}: [pr] visible is missing or empty")
    if not conf.get("docs"):
        raise SettingsError(f"{SETTINGS}: [pr] docs is missing or empty")
    extras = conf.get("pyproject_extras", True) and "pyproject.toml" in changed and _extras_changed(root, base)
    deps = conf.get("dependency_files", [])
    if deps and not extras and all(matches(f, deps) for f in changed):
        return []
    visible = [f for f in changed if matches(f, conf.get("visible", [])) and not matches(f, conf.get("not_visible", []))]
    if extras:
        visible.append("pyproject.toml (its extras)")
    if not visible:
        return []
    if any(matches(f, conf.get("docs", [])) for f in changed):
        return []
    reason = docs_reason(body)
    if reason is not None and reason_is_real(reason, conf.get("placeholder", "")):
        return []
    shown = ", ".join(visible[:5]) + (f" and {len(visible) - 5} more" if len(visible) > 5 else "")
    if reason is None:
        why = "and the description has no `Docs: not needed because <reason>` line"
    else:
        why = "and the `Docs: not needed because` line gives no real reason (at least three words, not the template's placeholder)"
    return [
        f"This pull request changes what users see ({shown}) but no documentation, {why}. "
        "Update the README or docs/ in this pull request (a CHANGELOG line alone doesn't count), or add the line "
        "`Docs: not needed because <reason>` to the description with a real reason. "
        "Editing the description reruns this check."
    ]


def _extras(text: str):
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    return (data.get("project") or {}).get("optional-dependencies") or {}


def _extras_changed(root: Path, base: str) -> bool:
    """Whether the pull request adds or removes an extra in pyproject.toml (by name)."""
    head = (root / "pyproject.toml").read_text(encoding="utf-8")
    try:
        before = _git(root, "show", f"{base}:pyproject.toml")
    except SettingsError:
        return True
    old, new = _extras(before), _extras(head)
    if old is None or new is None:
        return True
    return set(old) != set(new)


def _event(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    pr = data.get("pull_request") or {}
    return pr.get("body") or "", (pr.get("head") or {}).get("ref") or "", pr.get("title") or ""


# --- Main --------------------------------------------------------------------


def load_settings(root: Path) -> dict:
    path = root / SETTINGS
    if not path.is_file():
        raise SettingsError(f"{SETTINGS} is missing; every repository using this script needs one")
    with open(path, "rb") as f:
        try:
            return tomllib.load(f)
        except tomllib.TOMLDecodeError as error:
            raise SettingsError(f"{SETTINGS}: {error}") from None


def run_checks(root: Path, settings: dict) -> list[str]:
    links_conf = settings.get("links", {})
    files = tracked_markdown(root, links_conf.get("exclude", ["notes/"]))
    problems = check_links(root, files, set(links_conf.get("pypi_readmes", [])))
    problems += check_commands(root, settings)
    problems += check_components(root, settings)
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check that the documentation matches the repository.")
    parser.add_argument("--root", default=None, help="the repository (default: the parent of this file's folder)")
    parser.add_argument("--pr", metavar="BASE", help="check a pull request against BASE instead")
    parser.add_argument("--event", help="the GitHub event payload (default: GITHUB_EVENT_PATH)")
    parser.add_argument("--body-file", help="read the pull request description from this file")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    try:
        settings = load_settings(root)
        if args.pr:
            body, head_ref, title = "", "", ""
            if args.body_file:
                body = Path(args.body_file).read_text(encoding="utf-8")
            else:
                event = args.event or os.environ.get("GITHUB_EVENT_PATH")
                if event:
                    body, head_ref, title = _event(event)
            problems = check_pr(root, settings, args.pr, body, head_ref, title)
        else:
            problems = run_checks(root, settings)
    except (SettingsError, KeyError, OSError, ValueError) as error:
        print(f"check_docs.py: {error}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if problems:
        print(f"check_docs.py: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
