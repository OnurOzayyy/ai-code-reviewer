from marshmallow.utils import ensure_text_type


def test_bytes_subclass_decode_result_is_normalized_to_text():
    class CustomBytes(bytes):
        def decode(self, *args, **kwargs):
            return 123

    result = ensure_text_type(CustomBytes(b"value"))
    assert result == "123"
    assert isinstance(result, str)
