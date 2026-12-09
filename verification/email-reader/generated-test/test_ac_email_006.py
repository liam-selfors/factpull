# hotdocs-criterion: sha256:8e1dca1c30c91b80c8d8d2273ddd128347aa65548448c6b3308c27fc6b45e5df
import pytest

import email_reader


CASES = [
    (
        "Awesome\n--------------------------\nJeff Golden\nSent By Mark",
        "Awesome",
    ),
    (
        "Will do.\n\n -----Original Message-----\nFrom: \tKitchen, Louise\nSent:\tMonday",
        "Will do.",
    ),
    (
        "Sounds better.\n\nFred Sampaio\n05/26/2001 10:51 AM\n  To:\tRemi\ncc:\tOrlando",
        "Sounds better.",
    ),
]


@pytest.mark.parametrize("body, expected", CASES)
def test_ac_email_006_clean_body_cuts_signature_and_reply_headers(body, expected):
    result = email_reader.clean_body(body)
    assert isinstance(result, str)
    assert result == expected


def test_ac_email_006_dash_rule_line_cuts_mobile_signature():
    body = "Awesome\n--------------------------\nJeff Golden\nSent By Mark"
    result = email_reader.clean_body(body)
    assert result == "Awesome"
    assert "Jeff Golden" not in result
    assert "Sent By Mark" not in result


def test_ac_email_006_indented_original_message_cuts_rest():
    body = "Will do.\n\n -----Original Message-----\nFrom: \tKitchen, Louise\nSent:\tMonday"
    result = email_reader.clean_body(body)
    assert result == "Will do."
    assert "Original Message" not in result
    assert "Kitchen" not in result


def test_ac_email_006_notes_to_header_drops_name_and_date_above():
    body = "Sounds better.\n\nFred Sampaio\n05/26/2001 10:51 AM\n  To:\tRemi\ncc:\tOrlando"
    result = email_reader.clean_body(body)
    assert result == "Sounds better."
    assert "Fred Sampaio" not in result
    assert "05/26/2001" not in result
    assert "Remi" not in result
    assert "Orlando" not in result