# Audio Reader — Non-Functional Constraints

- **Standard library**, plus `faster-whisper` (module `faster_whisper`), imported only inside `whisper_transcribe`. Tests pass their own `transcribe` or put a stand-in `faster_whisper` module in `sys.modules`; no test loads a speech model.
- **No network** at read time beyond what `faster-whisper` needs to fetch its model the first time.
- **Cache.** A cached transcript is read without calling `transcribe`.
