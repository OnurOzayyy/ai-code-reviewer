import pytest

from marshmallow import Schema, class_registry
from marshmallow.exceptions import RegistryError


def test_schema_can_be_looked_up_by_module_qualified_name():
    class QualifiedRegistryLookupSchema(Schema):
        pass

    qualified_name = (
        f"{QualifiedRegistryLookupSchema.__module__}."
        f"{QualifiedRegistryLookupSchema.__name__}"
    )

    try:
        resolved = class_registry.get_class(qualified_name)
    except RegistryError:
        pytest.fail("module-qualified schema name was not registered")

    assert resolved is QualifiedRegistryLookupSchema
