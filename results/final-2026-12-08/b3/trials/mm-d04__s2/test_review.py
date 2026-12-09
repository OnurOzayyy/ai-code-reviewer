import pytest
from marshmallow import validate


def test_range_accepts_inclusive_maximum():
    validator = validate.Range(max=5, max_inclusive=True)
    assert validator(5) == 5
