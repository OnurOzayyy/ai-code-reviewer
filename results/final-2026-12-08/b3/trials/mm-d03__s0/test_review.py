import pytest

from marshmallow import Schema, ValidationError, fields


def test_invalid_field_without_valid_data_is_omitted_from_partial_result():
    class Example(Schema):
        count = fields.Integer()

    with pytest.raises(ValidationError) as exc_info:
        Example().load({"count": "not-an-integer"})

    # Invalid fields without their own valid_data must not appear as None.
    assert exc_info.value.valid_data == {}
