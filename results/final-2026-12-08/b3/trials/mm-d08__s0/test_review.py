import pytest

from marshmallow.utils import get_value


def test_get_value_falls_back_to_sequence_attributes():
    # Lists support item lookup, but a string key raises TypeError. The documented
    # attribute fallback should still allow callers to retrieve list methods.
    value = get_value([], "append")
    assert callable(value)
    assert value.__name__ == "append"
