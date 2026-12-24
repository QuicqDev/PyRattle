import unittest

from pyrattl.signatures import SignatureSchemaError, validate_signature_schema


def valid() -> dict[str, object]:
    return {
        "name": "count",
        "argument": {"name": "text", "type": "str", "codec": "json"},
        "result": {"type": "int", "codec": "json"},
        "protocol": "json",
        "errors": [{"name": "invalid_request", "message": "bad request"}],
    }


class SignatureSchemaTests(unittest.TestCase):
    def test_valid_scalar_signature(self) -> None:
        self.assertEqual(validate_signature_schema(valid())["name"], "count")

    def test_unsupported_type_has_source_location(self) -> None:
        schema = valid()
        schema["argument"] = {"name": "text", "type": "bytes", "codec": "json"}
        with self.assertRaisesRegex(SignatureSchemaError, r"signature\.argument\.type"):
            validate_signature_schema(schema)

    def test_duplicate_names(self) -> None:
        schema = valid()
        schema["result"] = {"name": "text", "type": "int", "codec": "json"}
        with self.assertRaisesRegex(SignatureSchemaError, "duplicate name"):
            validate_signature_schema(schema)

    def test_unknown_codec_fields(self) -> None:
        schema = valid()
        schema["argument"] = {
            "name": "text", "type": "str", "codec": {"name": "json", "width": 1}
        }
        with self.assertRaisesRegex(SignatureSchemaError, "unknown codec fields"):
            validate_signature_schema(schema)


if __name__ == "__main__":
    unittest.main()
