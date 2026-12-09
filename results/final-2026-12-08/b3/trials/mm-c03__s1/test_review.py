import pytest

from marshmallow import ValidationError, validate


class ChangingRange(validate.Range):
    @property
    def message_gte(self):
        self.reads = getattr(self, "reads", 0) + 1
        return f"gte-{self.reads}"


def test_range_preserves_subclass_message_property_evaluation():
    validator = ChangingRange(min=2, max=4)

    with pytest.raises(ValidationError, match="Must be gte-2 2 and less than or equal to 4\\."):
        validator(1)
