# Audio samples

| File | From | License | Made with |
| --- | --- | --- | --- |
| `ami-ES2002d-first20.ogg` | [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/), meeting ES2002d, mixed headset recording, first 20 minutes | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribution: AMI Consortium, "The AMI Meeting Corpus" (Carletta et al., 2005). Cut and re-encoded as 16 kHz mono Opus. | `ami_audio_excerpt.py ES2002d.Mix-Headset.wav ami-ES2002d-first20.ogg 20` |

The same meeting's manual transcript is `../conversations/ami-ES2002d.vtt`.
Built together, facts from the recording and from the transcript should
mostly agree; where speech recognition misheard, they become
discrepancies. The recording has no speaker labels, so every segment's
sender is the recording itself.

`answer-key.json` lists decisions made in these 20 minutes, for
`tools/samples/score_extraction.py`.
