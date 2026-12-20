# AC-AUDIO-003

Covers: R-AUDIO-002
Kind: generated-test

```gherkin
Given the module audio_reader
And a stand-in module "faster_whisper" placed in sys.modules whose WhisperModel(model, device, compute_type) records its
  arguments and whose transcribe(path, vad_filter, beam_size) records its arguments and returns
  (iter([types.SimpleNamespace(start=0, end=1.5, text=" Hi")]), types.SimpleNamespace(language="en"))
When whisper_transcribe("a.wav", "small") is called
Then it returns [(0.0, 1.5, " Hi")] whose times are floats
And WhisperModel was called with ("small", device="cpu", compute_type="int8")
And transcribe was called with ("a.wav", vad_filter=True, beam_size=5)

Given sys.modules["faster_whisper"] set to None, so that importing it raises ImportError
When whisper_transcribe("a.wav", "small") is called
Then it raises AudioReadError whose message contains "pip install faster-whisper"

And AUDIO_MODEL is "small", PARTICIPANT_NAME is "speaker", and EXTENSIONS is
  (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".webm")
```
