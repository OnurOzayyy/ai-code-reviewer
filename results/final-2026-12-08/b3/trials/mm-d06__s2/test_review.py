import pytest
from marshmallow import Schema, fields


class IntegerSchema(Schema):
    value = fields.Integer()


def test_missing_integer_attribute_is_omitted():
    # An absent field without a dump default is omitted, not serialized as a number.
    assert IntegerSchema().dump({}) == {}
