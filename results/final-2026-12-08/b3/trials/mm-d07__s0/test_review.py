from marshmallow.error_store import ErrorStore


def test_indexed_field_error_keeps_index_as_outer_key():
    store = ErrorStore()
    store.store_error(["bad"], field_name="name", index=2)
    assert store.errors == {2: {"name": ["bad"]}}
