"""Rates written "per cent" or in words are read as rates, in obligations and comparison."""

import pytest

from rag.legal_insights import PERCENT
from rag.obligations import extract


@pytest.mark.parametrize("text,found", [
    ("The fee is 2 per cent of revenue.", "2 per cent"),
    ("The fee is 2.5 per-cent of revenue.", "2.5 per-cent"),
    ("Interest accrues at five percent annually.", "five percent"),
    ("Interest accrues at five (5) per cent annually.", "five (5) per cent"),
    ("Interest accrues at five (5%) percent annually.", "five (5%) percent"),
    ("Interest accrues at 5% annually.", "5%"),
])
def test_rates_in_words_are_read(text, found):
    assert [m.group(0) for m in PERCENT.finditer(text)] == [found]


def test_unrelated_words_are_not_rates():
    assert not PERCENT.search("The Parties agree on a per diem and one cent coin.")


def test_per_cent_fee_becomes_an_obligation_row():
    rows = extract([{"title": "Fees", "text": "The fee is 2 per cent of revenue."}])["obligations"]
    assert rows and rows[0]["rates"] == ["2 per cent"]


def test_a_figure_repeated_in_brackets_is_read_once():
    found = [m.group(0) for m in PERCENT.finditer("Rent increases by three percent (3%) each year.")]
    assert found == ["3%"]
