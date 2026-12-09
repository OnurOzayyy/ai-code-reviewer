import pytest

from marshmallow.utils import from_timestamp


@pytest.mark.parametrize("value", [True, False])
def test_from_timestamp_rejects_booleans(value):
    with pytest.raises(ValueError, match="Not a valid POSIX timestamp"):
        from_timestamp(value)
