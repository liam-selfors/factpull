# AC-EMAIL-005

Covers: R-EMAIL-002
Kind: generated-test

```gherkin
Given a file "brazil.mbox" holding, in order, four messages with no In-Reply-To or References headers:
  (1) Message-ID "<r1@x>", From "remi@example.com", Date "Fri, 25 May 2001 06:19:51 -0700", Subject "Re: MAE measures",
      body "Prepare an action plan.\n\n\n\nOrlando Gonzalez\n05/25/2001 04:52 AM\nTo:\tRemi Collonges\ncc:\tJoe\nSubject:\tmae measures\n\nOld text"
  (2) Message-ID "<o1@x>", From "orlando@example.com", Date "Fri, 25 May 2001 04:52:25 -0700", Subject "mae  measures",
      body "Can you review?"
  (3) Message-ID "<n1@x>", From "cy@example.com", Date "Sat, 26 May 2001 09:00:00 -0700", Subject "", body "No subject"
  (4) Message-ID "<n2@x>", From "cy@example.com", Date "Sat, 26 May 2001 10:00:00 -0700", no Subject header, body "None either"
When read_email(path, "sources/brazil.mbox") is called
Then it returns three conversations, in order "<o1@x>", "<n1@x>" and "<n2@x>"
And the first has title "MAE measures" and messages "<o1@x>" then "<r1@x>", both with conversation_id "<o1@x>"
  and reply_to None, and the text of "<r1@x>" is "Prepare an action plan."
```
