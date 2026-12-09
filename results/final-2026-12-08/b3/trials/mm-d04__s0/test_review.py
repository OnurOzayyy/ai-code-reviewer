import pytest

from marshmallow import ValidationError
from marshmallow.validate import Range


def test_inclusive_max_accepts_the_boundary():
    assert Range(max=5, max_inclusive=True)(5) == 5


def test_exclusive_max_rejects_the_boundary():
    with pytest.raises(ValidationError):
        Range(max=5, max_inclusive=False)(5)
