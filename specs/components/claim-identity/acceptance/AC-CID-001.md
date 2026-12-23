# AC-CID-001

Covers: R-CID-001
Kind: generated-test

```gherkin
Given observations built as {"observation_id", "run_id", "claim_key": fact-ledger claim_key(fact), "fact"} with facts in
  the fp-records to_dict form, evidence {"source_id": "s", "location": {"start", "end"}, "quote": "q", "confidence": 0.9}
  (start and end None unless given),
  and sources mapping runs "r1", "r2" to "s" and "r3" to "t"
When score, similar and tokens are called as below
Then score is 99 for two entity facts of type "decision" named "LCD screen" and "lcd  Screen" in r1 and r2
And score is 3 for entity "jog-dial for volume" (start 0, end 10, r1) and "jog-dial as volume control" (start 5, end 20, r2)
And score is 0 for the same pair when the second is in r3 (another source)
And score is 0 for attributes of decision "LCD screen" with attribute "value", value "very small" and attribute "size",
  value "basic" (different slot and value), and 2 when the second is named "the LCD screen" and has attribute "Value"
  and value "basic, small" (another key, a similar name and the same slot)
And score is 0 for relationships "remove LCD display" supersedes "include small LCD screen" and "remove LCD display"
  supersedes "interface type", and 2 when the second's target is "include basic LCD screen"
And similar("the volume dial", "volume dial") is True, similar("use tmux", "use nohup or tmux") is True,
  similar("", "") is True and similar("a b", "c d") is False, and tokens("The Jog-Dial, for 2") is {"jog", "dial", "2"}
```
