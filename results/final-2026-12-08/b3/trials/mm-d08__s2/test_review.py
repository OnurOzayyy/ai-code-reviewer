import pytest

from marshmallow.utils import get_value


def test_get_value_falls_back_to_attributes_when_item_lookup_rejects_string_key():
    items = []

    assert get_value(items, "append") == items.append
