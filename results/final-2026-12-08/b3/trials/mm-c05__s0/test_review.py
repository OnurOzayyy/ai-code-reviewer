from marshmallow.utils import ensure_text_type


def test_bytes_subclass_decode_result_is_coerced_to_text():
    class NonTextDecode(bytes):
        def decode(self, encoding="utf-8", errors="strict"):
            return 42

    result = ensure_text_type(NonTextDecode(b"value"))
    assert result == "42"
    assert isinstance(result, str)
