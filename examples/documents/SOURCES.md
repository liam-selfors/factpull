# Document samples

PDF, Word and HTML files for testing Factpull's document reader and fact
extraction from documents. Two are real public documents; the Word file
is synthetic.

| File | From | License | Made with |
| --- | --- | --- | --- |
| `senate-levin-2002-05-07.pdf` | Senator Carl Levin's opening statement at the May 7, 2002 hearing of the Senate Permanent Subcommittee on Investigations, "The Role of the Board of Directors in Enron's Collapse"; [hsgac.senate.gov](https://www.hsgac.senate.gov/wp-content/uploads/imo/media/doc/levin050702.pdf), 4 pages | Public domain: a work of the United States government (17 U.S.C. § 105). | Downloaded as is. |
| `wikipedia-sherron-watkins.html` | Wikipedia, ["Sherron Watkins"](https://en.wikipedia.org/w/index.php?oldid=1319117589), revision 1319117589 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Attribution: Wikipedia contributors. Citations, edit links and the reference and link sections are removed; the page footer carries the attribution. | `wiki_to_html.py RENDERED.html wikipedia-sherron-watkins.html "Sherron Watkins" 1319117589`, from `index.php?oldid=1319117589&action=render` |
| `ami-final-design-report.docx` | **Synthetic.** A final design report for the remote control designed in AMI meeting ES2002d (`../conversations/ami-ES2002d.vtt`). Not part of the AMI corpus. | Written for these samples. | `make_ami_report.py ami-final-design-report.docx` |

Expected checks:

- The PDF prints a browser header and footer on every page ("United States
  Senate http://... 1 of 4"); they become their own paragraphs, and
  page 3's last paragraph runs on to page 4.
- The Word report says the case is 2 cm thick; the meeting settles on
  2.5 cm. Built together with the meeting, that is a `value_conflict`.
- The Wikipedia infobox is a table whose first row has one cell, so its
  rows read as `label | value`.

`answer-key.json` lists what extraction should find in each file, for
`tools/samples/score_extraction.py`.
