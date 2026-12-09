import datetime as dt

from marshmallow.utils import is_aware


def test_naive_datetime_subclass_overriding_utcoffset_is_not_aware():
    class NaiveSubclass(dt.datetime):
        def utcoffset(self):
            return dt.timedelta(0)

    value = NaiveSubclass(2024, 1, 1)
    assert value.tzinfo is None
    assert is_aware(value) is False
