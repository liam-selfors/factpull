# hotdocs-criterion: sha256:6860c42bb9d96fdb7bad8e5f6b841eb904214d4c7d45e89b0107b37c4a8c621a
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_012_shortened_names_keep_keys_and_links():
    T = "t" * 62
    parent_rows = [["1", "a"], ["2", "b"]]
    child_rows = [["1", "1", "x"], ["2", "1", "y"], ["3", "2", "z"]]

    parent = table_profiler.profile_table(T, "s.json", [T + "_id", "v"], parent_rows)
    child = table_profiler.profile_table(
        T + ".kids",
        "s.json",
        [T + ".kids_id", T + "_id", "w"],
        child_rows,
    )

    # Parent names and key
    assert field(parent, "name") == T
    assert field(parent, "full_name") == T
    assert list(field(parent, "primary_key")) == [table_profiler.shorten_name(T + "_id")]

    # Child full name and key
    assert field(child, "full_name") == T + "_kids"
    assert list(field(child, "primary_key")) == [table_profiler.shorten_name(T + "_kids_id")]

    rows_by_table = {
        field(parent, "name"): parent_rows,
        field(child, "name"): child_rows,
    }

    result = table_profiler.find_relationships([parent, child], rows_by_table)
    result = list(result)

    assert len(result) == 1
    inc = result[0]
    link_col = table_profiler.shorten_name(T + "_id")
    assert field(inc, "from_table") == field(child, "name")
    assert field(inc, "from_column") == link_col
    assert field(inc, "to_table") == field(parent, "name")
    assert field(inc, "to_column") == link_col