# hotdocs-criterion: sha256:dfed3f31903d2e60d2c1a85893d54fdf507a4ede9993515210356ac828cd57ca
"""AC-EMAIL-003: clean_body and html_to_text transform text as their interface states."""

import email_reader


def test_clean_body_crlf_blank_lines_quote_and_forwarded_original():
    text = (
        "Hi team,\r\n\r\n\r\n\r\nPlan is set.  \r\n  > old quote\r\nThanks\r\n"
        "-----Original Message-----\r\nFrom: x"
    )
    result = email_reader.clean_body(text)
    assert result == "Hi team,\n\nPlan is set.\nThanks"


def test_clean_body_cuts_signature_separator():
    result = email_reader.clean_body("Short\n--\nSig")
    assert result == "Short"


def test_html_to_text_lines():
    html = (
        "<div>Price:&nbsp;<b>10&amp;nbsp;</b></div>"
        "<script>x()</script>"
        "<p>Line   two</p>a<br>b"
    )
    result = email_reader.html_to_text(html)
    assert isinstance(result, str)
    lines = [line for line in result.split("\n") if line != ""]
    assert lines == ["Price: 10&nbsp;", "Line two", "a", "b"]