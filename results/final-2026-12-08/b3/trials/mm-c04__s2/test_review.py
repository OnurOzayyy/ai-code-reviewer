import datetime as dt

from marshmallow.utils import is_aware


def test_datetime_without_tzinfo_is_not_aware_even_if_subclass_overrides_utcoffset():
    class OverriddenOffsetDateTime(dt.datetime):
        def utcoffset(self):
            return dt.timedelta(0)

    value = OverriddenOffsetDateTime(2024, 1, 1)
    assert value.tzinfo is None
    assert is_aware(value) is False
