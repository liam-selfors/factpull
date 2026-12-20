# AC-AUDIO-001

Covers: R-AUDIO-001
Kind: generated-test

```gherkin
Given the module audio_reader
And a file "standup.WAV" whose bytes are b"RIFF-fake-audio"
And a stub transcribe that records its calls and returns
  [(0.5, 2.25, " We ship  Friday. "), (2.5, 3.0, "   "), (61.0004, 63.5, "Bo owns\nthe notes.")]
When read_audio(path, "sources/standup.WAV", transcribe=stub) is called
Then the stub was called once, with (path, "small")
And it returns a Conversation equal to
  Conversation(conversation_id="sources/standup.WAV", source_id="sources/standup.WAV", medium="meeting", title="standup",
    started_at=None,
    participants=[Participant(participant_id="audio:sources/standup.WAV", display_name="speaker", email=None, handle=None)],
    messages=[
      Message(message_id="sources/standup.WAV#1", conversation_id="sources/standup.WAV", sender="audio:sources/standup.WAV",
        sent_at=None, start_seconds=0.5, end_seconds=2.25, reply_to=None, text="We ship Friday.", location="00:00:00.500"),
      Message(message_id="sources/standup.WAV#2", conversation_id="sources/standup.WAV", sender="audio:sources/standup.WAV",
        sent_at=None, start_seconds=61.0, end_seconds=63.5, reply_to=None, text="Bo owns the notes.", location="00:01:01.000")])

Given a file "notes.txt" with the text "hello"
When read_audio is called on it with the stub
Then it raises AudioReadError whose message contains "notes.txt", and the stub was not called

Given "missing.mp3" does not exist
When read_audio is called on it with the stub
Then it raises AudioReadError whose message contains "missing.mp3"

Given a stub that raises RuntimeError("decoder failed")
When read_audio is called on "standup.WAV" with it
Then it raises AudioReadError whose message contains "standup.WAV" and "decoder failed"

Given a stub that returns [(0.0, 1.0, "  ")]
When read_audio is called on "standup.WAV" with it
Then it raises AudioReadError whose message contains "standup.WAV" and "no speech"
```
