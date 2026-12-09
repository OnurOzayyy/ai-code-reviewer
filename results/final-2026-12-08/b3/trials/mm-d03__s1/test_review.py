import pytest

from marshmallow import Schema, ValidationError, fields


class AlwaysInvalid(fields.Field):
    def _deserialize(self, value, attr, data, **kwargs):
        raise ValidationError("bad")


class ExampleSchema(Schema):
    x = AlwaysInvalid()


def test_field_without_valid_data_is_omitted_from_partial_valid_data():
    with pytest.raises(ValidationError) as exc:
        ExampleSchema().load({"x": "v"})

    assert exc.value.valid_data == {}
