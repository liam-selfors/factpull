# AC-AUDIO-002

Covers: R-AUDIO-001
Kind: generated-test

```gherkin
Given the module audio_reader, a cache directory c, a file "m.ogg" whose bytes are b"ogg-bytes",
  and a stub transcribe that counts its calls and returns [(1.0, 2.0, "Plastic case, élan.")]
When read_audio(path, "m.ogg", transcribe=stub, model="tiny", cache_dir=c) is called twice
Then the stub was called once, with (path, "tiny")
And the file <c>/transcripts/<sha256 hex of b"ogg-bytes">-tiny.json exists and its UTF-8 text is exactly
  '[[1.0, 2.0, "Plastic case, élan."]]'
And both calls return equal Conversations whose one message has text "Plastic case, élan."

When read_audio(path, "m.ogg", transcribe=stub, model="base", cache_dir=c) is called
Then the stub has been called twice in all (the cache file names the model)

When read_audio(path, "m.ogg", transcribe=stub) is called with no cache_dir
Then the stub has been called three times in all, and no new file was written under c
```
