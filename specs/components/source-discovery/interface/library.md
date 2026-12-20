# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `source_discovery.py`.

```
detect_kind(path: str) -> tuple[str, str] | None
discover(paths: list[str], exclude: list[str], workspace: str, *, repo_root: str = ".") -> list[Source]
compare(sources: list[Source], state_path: str) -> ScanResult
save_state(sources: list[Source], state_path: str) -> None
class DiscoveryError(Exception)
```

`Source` is `fp-records`' `Source`, reached through dependency loading
with `repo_root`. The module exposes that class as its attribute `Source`
(loaded from the current working directory's `gen/` at import time), so
callers build sources with `source_discovery.Source(...)`; `compare` and
`save_state` read only a source's `source_id` and `content_hash`. `ScanResult` is a dataclass (`eq=True`) with the fields
of `interface/data/ScanResult.md`.

## Kinds by extension

`detect_kind` looks only at the file name's last extension, compared
case-insensitively, and returns `(kind, media_type)`:

| Extension | Kind | Media type |
| --- | --- | --- |
| `.csv` | `table` | `text/csv` |
| `.tsv` | `table` | `text/tab-separated-values` |
| `.xlsx` | `table` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
| `.json` | `tree` | `application/json` |
| `.jsonl`, `.ndjson` | `tree` | `application/x-ndjson` |
| `.xml` | `tree` | `application/xml` |
| `.log` | `log` | `text/plain` |
| `.txt` | `text` | `text/plain` |
| `.md`, `.markdown` | `text` | `text/markdown` |
| `.html`, `.htm` | `text` | `text/html` |
| `.pdf` | `text` | `application/pdf` |
| `.docx` | `text` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `.eml` | `text` | `message/rfc822` |
| `.mbox` | `text` | `application/mbox` |
| `.vtt` | `text` | `text/vtt` |
| `.srt` | `text` | `application/x-subrip` |
| `.zip` | `tree` | `application/zip` |
| `.wav` | `audio` | `audio/wav` |
| `.mp3` | `audio` | `audio/mpeg` |
| `.m4a` | `audio` | `audio/mp4` |
| `.flac` | `audio` | `audio/flac` |
| `.ogg`, `.opus` | `audio` | `audio/ogg` |
| `.webm` | `audio` | `audio/webm` |

Any other extension, or none, returns `None`.

## Source ids

A file inside `workspace` gets its path relative to `workspace` with `/`
separators (`sources/a/b.csv`). A file outside `workspace` gets its
absolute path with `/` separators. `exclude` patterns are matched with
`fnmatch.fnmatchcase` against the source id.

## State file

The state file's text is exactly
`json.dumps({source_id: content_hash, ...}, indent=2, sort_keys=True) + "\n"`
(default separators and `ensure_ascii`), encoded as UTF-8.
`save_state` creates parent directories.
