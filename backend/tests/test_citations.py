"""Citation parsing: models sometimes use full-width brackets or grouped numbers."""
from __future__ import annotations

import pytest

from backend.rag.answer import parse_cited_indices


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Fact one [1]. Fact two [2].", {1, 2}),
        ("Fact one 【1】. Fact two 【2】.", {1, 2}),
        ("Both support this [1, 2].", {1, 2}),
        ("Both support this [1، 2].", {1, 2}),
        ("Mixed [1] and 【2】 and [3, 4].", {1, 2, 3, 4}),
        ("Duplicate [1] and [1].", {1}),
        ("Out of range [9] with one source.", set()),
        ("No citations here.", set()),
    ],
)
def test_parse_cited_indices(text: str, expected: set[int]) -> None:
    assert parse_cited_indices(text, n_sources=4) == expected


def test_indices_are_ignored_when_outside_source_range() -> None:
    assert parse_cited_indices("Only [1] is valid; [2] is not.", n_sources=1) == {1}
