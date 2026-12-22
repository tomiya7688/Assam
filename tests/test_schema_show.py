"""schema-show（JSON schemaの版と項目の表示）の検査。

同梱のschemaから版と項目を取り出し、宣言のない版は推測せず空にすることを確かめる。
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from assam import cli, schema_tools


class ListSchemasTest(unittest.TestCase):
    def test_registry_v3_reports_const_version_and_fields(self):
        rows = {row["file"]: row for row in schema_tools.list_schemas()}
        registry = rows["instruction-registry-v3.schema.json"]
        self.assertEqual(registry["versions"], [3])
        self.assertEqual(
            registry["fields"], ["schema_version", "profiles", "instructions"]
        )
        self.assertEqual(
            registry["required"], ["schema_version", "profiles", "instructions"]
        )

    def test_enum_versions_are_listed_in_order(self):
        rows = {row["file"]: row for row in schema_tools.list_schemas()}
        self.assertEqual(
            rows["target-mapping-v5.schema.json"]["versions"], [2, 3, 4, 5]
        )

    def test_schema_without_declared_version_has_empty_versions(self):
        rows = {row["file"]: row for row in schema_tools.list_schemas()}
        self.assertEqual(rows["assam-core-profile-v1.schema.json"]["versions"], [])

    def test_rows_are_sorted_by_file_name(self):
        names = [row["file"] for row in schema_tools.list_schemas()]
        self.assertEqual(names, sorted(names))
        self.assertTrue(names)

    def test_declared_versions_reads_const_then_enum(self):
        self.assertEqual(
            schema_tools.declared_versions(
                {"properties": {"schema_version": {"const": 1}}}
            ),
            [1],
        )
        self.assertEqual(schema_tools.declared_versions({}), [])

    def test_malformed_schema_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "broken.schema.json").write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                schema_tools.list_schemas(Path(tmp))


class SchemaShowCliTest(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_text_output_shows_version_and_fields(self):
        code, text = self.run_cli(["schema-show"])
        self.assertEqual(code, 0)
        self.assertIn(
            "instruction-registry-v3.schema.json: ASSAM instruction registry v3", text
        )
        self.assertIn("  version: 3", text)
        self.assertIn("  fields: schema_version, profiles, instructions", text)

    def test_json_output_is_the_list_of_rows(self):
        code, text = self.run_cli(["schema-show", "--format", "json"])
        self.assertEqual(code, 0)
        rows = json.loads(text)
        self.assertEqual(rows, schema_tools.list_schemas())


if __name__ == "__main__":
    unittest.main()
