import pytest

from src.utils.timezone_utils import TIMEZONE_VALUES, TIMEZONES, search_timezones


def test_catalog_is_valid_and_searchable():
    assert len(TIMEZONES) == len(TIMEZONE_VALUES) > 25
    for zone in TIMEZONES:
        assert len(zone.value) <= 32
        assert len(zone.label) <= 100
        assert zone in search_timezones(zone.name)
        assert zone in search_timezones(zone.abbreviation)
        assert zone in search_timezones(zone.offset)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("mOuNt", "UTC-07:00 (MST)"),
        (" mst ", "UTC-07:00 (MST)"),
        ("utc-7", "UTC-07:00 (MST)"),
        ("-07:00", "UTC-07:00 (MST)"),
        ("+5:30", "UTC+05:30 (IST)"),
        ("UTC+05", "UTC+05:45 (NPT)"),
        ("epal", "UTC+05:45 (NPT)"),
        ("UTC+00:00", "UTC±00:00 (UTC)"),
        ("+14", "UTC+14:00 (LINT)"),
        ("UTC+1", "UTC+14:00 (LINT)"),
        ("UTC+1", "UTC+01:00 (CET)"),
    ],
)
def test_search(query, expected):
    assert expected in [zone.value for zone in search_timezones(query)]


def test_search_limits_and_ranking():
    assert len(search_timezones("")) == len(search_timezones("time")) == 25
    assert search_timezones("mountian") == []
    assert [zone.value for zone in search_timezones("cSt")[:2]] == [
        "UTC-06:00 (CST)",
        "UTC+08:00 (CST)",
    ]
