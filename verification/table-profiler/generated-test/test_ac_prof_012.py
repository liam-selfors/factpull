# hotdocs-criterion: sha256:d5fb936faa42ef63717c0647471049311af8002d8712fadd6f4d7436e322ca7f
"""AC-PROF-012: a table whose name is shortened keeps its generated key and its links."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def full_name_of(profile):
    full = field(profile, "full_name")
    return full if full != "" else field(profile, "name")


def test_ac_prof_012_shortened_table_names_keep_keys_and_links():
    T = "t" * 62
    shorten_name = table_profiler.shorten_name

    parent_rows = [["1", "a"], ["2", "b"]]
    child_rows = [["1", "1", "x"], ["2", "1", "y"], ["3", "2", "z"]]

    parent = table_profiler.profile_table(
        T, "s.json", [T + "_id", "v"], parent_rows
    )
    child = table_profiler.profile_table(
        T + ".kids", "s.json", [T + ".kids_id", T + "_id", "w"], child_rows
    )

    # Parent: name fits within 63 characters, so name and full name are T.
    assert field(parent, "name") == T
    assert full_name_of(parent) == T
    assert list(field(parent, "primary_key")) == [shorten_name(T + "_id")]

    # Child: full name is the unshortened normalized name.
    assert full_name_of(child) == T + "_kids"
    assert field(child, "name") == shorten_name(T + "_kids")
    assert list(field(child, "primary_key")) == [shorten_name(T + "_kids_id")]

    rows_by_table = {
        field(parent, "name"): parent_rows,
        field(child, "name"): child_rows,
    }

    result = table_profiler.find_relationships([parent, child], rows_by_table)
    result = list(result)

    assert len(result) == 1
    inclusion = result[0]
    assert field(inclusion, "from_table") == field(child, "name")
    assert field(inclusion, "from_column") == shorten_name(T + "_id")
    assert field(inclusion, "to_table") == field(parent, "name")
    assert field(inclusion, "to_column") == shorten_name(T + "_id")