from marshmallow.error_store import ErrorStore


def test_indexed_field_errors_are_grouped_by_index():
    store = ErrorStore()
    store.store_error(["bad"], "name", index=2)
    assert store.errors == {2: {"name": ["bad"]}}
