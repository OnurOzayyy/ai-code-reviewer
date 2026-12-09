import pytest

from marshmallow import ValidationError, validate


def test_inclusive_maximum_accepts_boundary():
    assert validate.Range(max=10, max_inclusive=True)(10) == 10


def test_exclusive_maximum_rejects_boundary():
    with pytest.raises(ValidationError):
        validate.Range(max=10, max_inclusive=False)(10)
