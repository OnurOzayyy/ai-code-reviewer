import pytest

from marshmallow import Schema, ValidationError, fields


class ListSchema(Schema):
    values = fields.List(fields.Int())


def test_list_field_rejects_mapping_input():
    with pytest.raises(ValidationError, match="Not a valid list"):
        ListSchema().load({"values": {"1": 2}})
