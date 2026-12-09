import pytest
from marshmallow import Schema, ValidationError, fields


class InnerSchema(Schema):
    value = fields.Integer(required=True)


class OuterSchema(Schema):
    child = fields.Nested(InnerSchema)


def test_nested_error_with_empty_valid_data_is_omitted():
    with pytest.raises(ValidationError) as exc_info:
        OuterSchema().load({"child": {"value": "not-an-integer"}})

    # The nested schema has no successfully deserialized fields. Preserve the
    # historical omission of that empty nested result from parent valid_data.
    assert exc_info.value.valid_data == {}
