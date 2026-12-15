"""Write the synthetic Word sample examples/documents/ami-final-design-report.docx:
a design report for the AMI ES2002d remote control. It is made up, not part of
the AMI corpus, and one value (thickness) deliberately differs from the meeting.

Usage: make_ami_report.py OUT.docx
"""
import sys

import docx


def table(doc, rows):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    for r, values in enumerate(rows):
        for c, value in enumerate(values):
            t.cell(r, c).text = value


def main(out):
    doc = docx.Document()
    doc.core_properties.title = "Remote Control Final Design Report"
    doc.add_heading("Remote control: final design report", level=1)
    doc.add_paragraph(
        "This report records the final design of the Real Reactions remote control, "
        "as agreed at the detailed design meeting.")
    doc.add_heading("Dimensions", level=2)
    table(doc, [["Dimension", "Value"], ["Height", "10 cm"], ["Width", "3 cm"], ["Thickness", "2 cm"]])
    doc.add_heading("Components", level=2)
    table(doc, [
        ["Component", "Choice"],
        ["Power source", "battery"],
        ["Case", "double-curved, plastic"],
        ["Chip", "regular chip"],
        ["Power button", "red, hold for two seconds for stand-by"],
        ["Volume", "jog-dial"],
        ["Display", "no LCD screen"],
    ])
    doc.add_paragraph("The case is yellow, the company colour, with normal coloured buttons.")
    doc.add_heading("Budget", level=2)
    doc.add_paragraph(
        "The production cost is 12.8 Euro, which is 0.3 Euro over the budget of 12.5 Euro. "
        "Management has to approve the overrun before production starts.")
    doc.add_heading("Next steps", level=2)
    doc.add_paragraph("The project manager sends this report to management by Friday.")
    doc.save(out)


if __name__ == "__main__":
    main(sys.argv[1])
