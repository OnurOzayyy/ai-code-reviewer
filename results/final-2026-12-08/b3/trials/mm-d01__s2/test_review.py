import pytest

from marshmallow import Schema, fields
from marshmallow.exceptions import StringNotCollectionError


def test_schema_only_rejects_mapping():
    schema_type = Schema.from_dict({"a": fields.String()})
    with pytest.raises(StringNotCollectionError):
        schema_type(only={"a": 1})
