# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 1 of 3.13: the JSON container of the encrypted catalog.
"""
import json
import unittest

from catalogtool.protect.container import (
    ContainerError,
    decode_container,
    encode_container,
    validate_name,
)


class TestContainerRoundTrip(unittest.TestCase):
    """The round trip of the container."""

    def test_an_empty_container_round_trips(self):
        data = encode_container({})
        self.assertEqual(decode_container(data), {})

    def test_the_files_round_trip(self):
        files = {
            "test-a1b2.yaml": "schema_version: 1\nid: test-a1b2\n",
            "test-c3d4.archived.yaml": "schema_version: 1\nid: test-c3d4\n",
        }
        data = encode_container(files)
        self.assertEqual(decode_container(data), files)

    def test_the_container_is_utf8_and_the_format_is_1(self):
        data = encode_container({"test-a1b2.yaml": "notes: привет\n"})
        self.assertIsInstance(data, bytes)
        text = data.decode("utf-8")
        parsed = json.loads(text)
        self.assertEqual(parsed["format"], 1)
        self.assertIn("привет", text)

    def test_the_writing_rules_of_36(self):
        """sort_keys, ensure_ascii=False and the separators."""
        files = {"b-a1b2.yaml": "b", "a-c3d4.yaml": "a"}
        text = encode_container(files).decode("utf-8")
        self.assertEqual(text, '{"files":{"a-c3d4.yaml":"a","b-a1b2.yaml":"b"},'
                              '"format":1}')

    def test_the_size_is_not_limited(self):
        files = {"test-a1b2.yaml": "x" * 100000}
        data = encode_container(files)
        self.assertEqual(decode_container(data), files)

    def test_a_name_with_non_ascii_content_is_kept(self):
        files = {"test-a1b2.yaml": "note: café"}
        self.assertEqual(decode_container(encode_container(files)), files)


class TestContainerNames(unittest.TestCase):
    """The names of the files of the container."""

    def test_a_record_file_name_is_valid(self):
        self.assertTrue(validate_name("test-a1b2.yaml"))
        self.assertTrue(validate_name("test-a1b2.archived.yaml"))

    def test_the_invalid_names_are_rejected(self):
        for name in ("../x", "a/b", "a\\b", ".x", ".hidden.yaml",
                     "not-a-record.txt", "x.yaml", "", "test-a1b2.yaml.bak"):
            with self.subTest(name=name):
                self.assertFalse(validate_name(name))

    def test_a_name_with_nul_is_rejected(self):
        self.assertFalse(validate_name("test\x00-a1b2.yaml"))

    def test_a_name_with_two_dots_is_rejected(self):
        self.assertFalse(validate_name("test..a1b2.yaml"))

    def test_the_encoding_rejects_an_invalid_name(self):
        with self.assertRaises(ContainerError):
            encode_container({"../x": "content"})

    def test_the_decoding_rejects_an_invalid_name(self):
        data = json.dumps({"format": 1, "files": {"../x": "content"}})
        with self.assertRaises(ContainerError):
            decode_container(data.encode("utf-8"))


class TestContainerReading(unittest.TestCase):
    """The reading rules of 3.6."""

    def test_duplicate_keys_are_rejected(self):
        data = b'{"format":1,"files":{"test-a1b2.yaml":"a","test-a1b2.yaml":"b"}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_duplicate_key_of_the_root_is_rejected(self):
        data = b'{"format":1,"format":1,"files":{}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_format_other_than_one_is_an_error(self):
        data = b'{"format":2,"files":{}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_missing_format_is_an_error(self):
        data = b'{"files":{}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_non_string_value_is_an_error(self):
        data = b'{"format":1,"files":{"test-a1b2.yaml":123}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_null_value_is_an_error(self):
        data = b'{"format":1,"files":{"test-a1b2.yaml":null}}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_a_missing_files_key_is_an_error(self):
        data = b'{"format":1}'
        with self.assertRaises(ContainerError):
            decode_container(data)

    def test_invalid_json_is_an_error(self):
        with self.assertRaises(ContainerError):
            decode_container(b"{not json")

    def test_a_root_that_is_not_an_object_is_an_error(self):
        with self.assertRaises(ContainerError):
            decode_container(b'["a"]')

    def test_the_encoding_rejects_a_non_string_value(self):
        with self.assertRaises(ContainerError):
            encode_container({"test-a1b2.yaml": 123})


if __name__ == "__main__":
    unittest.main()
