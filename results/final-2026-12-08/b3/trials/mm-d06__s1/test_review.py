from marshmallow import Schema, fields


def test_missing_attribute_without_dump_default_is_omitted():
    class ExampleSchema(Schema):
        value = fields.String()

    assert ExampleSchema().dump({}) == {}
