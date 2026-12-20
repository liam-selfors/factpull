# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `audio_reader.py`.

```
read_audio(path: str, source_id: str, *, transcribe=None, model: str = AUDIO_MODEL,
           cache_dir: str | None = None, repo_root: str = ".") -> Conversation
whisper_transcribe(path: str, model: str) -> list[tuple[float, float, str]]
AUDIO_MODEL = "small"
EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".webm")
PARTICIPANT_NAME = "speaker"
class AudioReadError(Exception)
```

`Conversation`, `Message` and `Participant` are `conv-records`', and
`format_offset` is `transcript-reader`'s, each reached through dependency
loading with `repo_root` (from `<repo_root>/gen/<slug>/` when it exists,
else from the tool root, the parent of the `gen` directory holding
`audio_reader.py`).

## Errors

`AudioReadError`, whose message contains `path`, is raised when the
file's extension, compared case-insensitively, is not in `EXTENSIONS`;
when the file does not exist or cannot be read; when the transcribe
function raises any exception (its `str()` is part of the message,
and an `AudioReadError` it raises passes through unchanged); and when
the transcript has no segment with text (the message also contains
`"no speech"`).

## Reading

The transcribe function is `transcribe` when given, else
`whisper_transcribe`; it is called as `transcribe(path, model)` and
returns a list of `(start, end, text)` with `start` and `end` in seconds.

## Cache

When `cache_dir` is not `None`, the cache file is
`<cache_dir>/transcripts/<digest>-<model>.json`, where `<digest>` is the
lowercase hex SHA-256 of the file's bytes. When it exists, its content,
a JSON list of `[start, end, text]` lists, is the transcript and the
transcribe function is not called. Otherwise the transcript is
computed and written there (directories created) as
`json.dumps([[start, end, text], ...], ensure_ascii=False)` in UTF-8,
before the conversation is built. With `cache_dir` `None` nothing is
read or written.

## Conversation

Each segment's text is collapsed (`" ".join(text.split())`); segments
whose text is then `""` are dropped, and the rest keep their order. The
result is one `Conversation` with `conversation_id` and `source_id`
`source_id`, `medium` `"meeting"`, `title` the file name without its
last extension, `started_at` `None`, `participants` one
`Participant(participant_id="audio:" + source_id,
display_name=PARTICIPANT_NAME)` with `email` and `handle` `None`, and
one `Message` per segment, the `k`-th (from 1) with `message_id`
`f"{source_id}#{k}"`, `conversation_id` `source_id`, `sender` the
participant's id, `sent_at` and `reply_to` `None`, `start_seconds` and
`end_seconds` the segment's start and end as floats rounded to 3
decimals, `text` the collapsed text and `location`
`format_offset(start_seconds)`.

## Default transcriber

`whisper_transcribe(path, model)` imports `faster_whisper` (an
`ImportError` becomes `AudioReadError` whose message contains
`"pip install faster-whisper"`), builds
`faster_whisper.WhisperModel(model, device="cpu", compute_type="int8")`,
calls its `transcribe(path, vad_filter=True, beam_size=5)`, which
returns `(segments, info)`, and returns `[(float(s.start), float(s.end),
s.text) for s in segments]`.
