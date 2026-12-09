# Conversation samples

Real, public conversations for testing Factpull's email, chat and meeting
readers. Each file was made by a script in `tools/samples/` and can be
rebuilt from the original download.

| File | From | License | Made with |
| --- | --- | --- | --- |
| `enron-brazil.mbox` | [Enron Email Dataset](https://www.cs.cmu.edu/~enron/), May 7, 2015 version, mailboxes `kitchen-l` and `lavorato-j`; 32 messages in three threads ("mae measures", "integration meeting", "originations schedule") | Public domain: released by FERC during its investigation. CMU asks users to be sensitive to the privacy of the people involved. | `enron_to_mbox.py MAILDIR enron-brazil.mbox "mae measures" "integration meeting" "originations schedule"` |
| `ami-ES2002d.vtt` | [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/), meeting ES2002d (final design meeting of a remote-control design team), manual annotations v1.6.2 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribution: AMI Consortium, "The AMI Meeting Corpus" (Carletta et al., 2005). Converted from NXT XML to WebVTT. | `ami_to_vtt.py ANNOTATIONS_DIR ES2002d ami-ES2002d.vtt` |
| `pythondev-help.zip` | [Software-related Slack Chats with Disentangled Conversations](https://zenodo.org/records/3627124) (Chatterjee and Damevski, MSR 2020), pythondev `#help`, 2019-01-02 and 2019-01-03; 520 messages | Zenodo lists "Other (Open)"; the repository has no license file. Collected with the channel admins' permission; user names are the dataset's pseudonyms. Rebuilt into Slack's export layout, each disentangled conversation as a thread. | `slackxml_to_export.py merged-pythondev-help.xml pythondev-help.zip 2019-01-02 2019-01-03` |

Two things in these files that the readers must handle:

- Enron messages have no `In-Reply-To` or `References` headers, so the
  email reader threads them by subject. Replies quote the earlier message
  in Lotus Notes style (name, date, then a `To:` line with a tab).
- AMI cues from different speakers overlap in time.
