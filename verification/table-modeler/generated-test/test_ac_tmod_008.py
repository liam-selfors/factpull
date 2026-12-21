# hotdocs-criterion: sha256:f6546ada692c4174c6b7187d340a549f4c6442a6bcb8ece31dbe375025459b07
"""AC-TMOD-008: surrogate_key_name shortens a 60-character entity's key name.

Covers: R-TMOD-002
"""

from pathlib import Path

import table_modeler


def _tool_root():
    gen = next(
        p for p in Path(table_modeler.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def test_ac_tmod_008_surrogate_key_name_of_60_char_entity_is_shortened():
    entity = "e" * 60
    assert entity == "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
    assert len(entity) == 60

    result = table_modeler.surrogate_key_name(entity, repo_root=str(_tool_root()))

    expected = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee_97b92840"
    assert result == expected
    assert len(result) == 63


def test_ac_tmod_008_surrogate_key_name_with_empty_repo_root_falls_back(tmp_path):
    # A repo_root without gen/table-profiler/ falls back to the tool root's copy.
    entity = "e" * 60

    result = table_modeler.surrogate_key_name(entity, repo_root=str(tmp_path))

    assert result == "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee_97b92840"
    assert len(result) == 63