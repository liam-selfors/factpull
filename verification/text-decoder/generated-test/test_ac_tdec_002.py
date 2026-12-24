# hotdocs-criterion: sha256:5495a54ffb805ecc040f11cf0b2ad64998ce7819369ad5c5c470dde2a90aa4b2
import text_decoder


def test_reads_records_non_utf8_decodes_and_reset_empties():
    text_decoder.reset_reads()

    text_decoder.decode(b"Jos\xe9", "a.csv")
    text_decoder.decode(b"ok", "b.csv")
    text_decoder.decode(b"\xff\xfeA\x00", "c.zip", "general/2025-03-01.json")

    expected = [
        ["a.csv", None, "cp1252"],
        ["c.zip", "general/2025-03-01.json", "utf-16-le"],
    ]
    first = text_decoder.reads()
    assert first == expected

    # Changing the returned list (outer and inner) does not change a later reads().
    first[0][2] = "changed"
    first[1].append("extra")
    first.append(["x", None, "cp1252"])
    first.pop(0)
    assert text_decoder.reads() == expected

    text_decoder.reset_reads()
    assert text_decoder.reads() == []


def test_read_text_records_cp1252_read(tmp_path):
    file_path = tmp_path / "t.csv"
    file_path.write_bytes(b"name\nJos\xe9\n")
    path = str(file_path)

    text_decoder.reset_reads()
    result = text_decoder.read_text(path)

    assert result == "name\nJos\u00e9\n"
    assert text_decoder.reads() == [[path, None, "cp1252"]]

    text_decoder.reset_reads()