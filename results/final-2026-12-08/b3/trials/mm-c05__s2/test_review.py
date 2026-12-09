from marshmallow.utils import ensure_text_type


def test_bytes_subclass_decode_result_is_coerced_to_text():
    class BytesWithNonTextDecode(bytes):
        def decode(self, encoding="utf-8", errors="strict"):
            return 123

    result = ensure_text_type(BytesWithNonTextDecode(b"ignored"))
    assert result == "123"
    assert isinstance(result, str)
