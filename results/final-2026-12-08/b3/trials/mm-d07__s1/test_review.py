import pytest

from marshmallow import Schema, ValidationError, fields


class ItemSchema(Schema):
    x = fields.Integer()


def test_many_field_errors_are_keyed_by_item_index():
    with pytest.raises(ValidationError) as exc:
        ItemSchema(many=True).load([{"x": "not-an-integer"}])

    assert exc.value.messages == {0: {"x": ["Not a valid integer."]}}
