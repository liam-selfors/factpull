# AC-CCH-005

Covers: R-CCH-004
Kind: generated-test

```gherkin
Given a conversation C (source_id "s", conversation_id "c", title "T", medium "chat", one participant) with 600
  messages, i from 0 to 599, whose texts are f"line {i}: " + " ".join(f"word{(i + k) % 40}" for k in range(5 + i % 13)),
  whose senders are the participant and whose locations are f"x.json message {i + 1}"
And the chunks K of chunk_conversations([C], max_chars=2000)
Then every chunk is at most 2000 characters, the chunks cover the text with no gap or overlap, and they start only
  at line starts
And there are at least 20 chunks

When, for each edit E below and for each of the positions 60, 300 and 540, a copy of C is edited and chunked again
  - a word added to the message at the position,
  - a message inserted after it (its location numbers after it shifted up by one, as a reader would),
  - the message at the position removed (later location numbers shifted down by one),
Then the new chunk texts not found among K's texts are consecutive chunks
And, with the original text's segments computed by the interface's rule, every chunk of K that ends at or before the
  start of the segment holding the edited message, or starts at or after the end of the segment after that one, has
  its text among the new chunks' texts
And with layout=1, the message inserted at position 60 changes at least 10 chunk texts
```
