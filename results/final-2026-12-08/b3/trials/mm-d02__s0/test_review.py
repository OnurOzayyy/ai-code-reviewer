import pytest

from marshmallow import Schema, fields


def test_nested_schema_can_be_selected_by_module_qualified_name():
    first = type(
        "ThingSchema",
        (Schema,),
        {"__module__": "pkg.first", "value": fields.Integer()},
    )
    type(
        "ThingSchema",
        (Schema,),
        {"__module__": "pkg.second", "value": fields.String()},
    )

    class ParentSchema(Schema):
        thing = fields.Nested("pkg.first.ThingSchema")

    assert isinstance(ParentSchema().fields["thing"].schema, first)
