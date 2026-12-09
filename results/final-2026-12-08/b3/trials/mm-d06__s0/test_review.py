from marshmallow import Schema, fields


def test_missing_string_field_is_omitted_from_dump():
    class Example(Schema):
        value = fields.String()

    assert Example().dump({}) == {}
