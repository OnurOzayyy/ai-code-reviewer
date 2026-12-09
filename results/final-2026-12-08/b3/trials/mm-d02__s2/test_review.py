import pytest

from marshmallow import Schema, fields
from marshmallow.exceptions import RegistryError


def test_nested_schema_can_be_resolved_by_module_qualified_name():
    class Child(Schema):
        value = fields.String()

    qualified_name = f"{Child.__module__}.Child"
    nested = fields.Nested(qualified_name)

    try:
        nested.schema
    except RegistryError:
        pytest.fail("qualified schema name should resolve")
