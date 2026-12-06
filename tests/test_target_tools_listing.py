"""対応表の一覧(target-list)・命令ごとの版(target-show --mnemonic)・2表の差分(target-diff)の検査。
また、ケース集の統計にtrap種別の件数が入ることを確かめる。
"""

import json
import unittest
from pathlib import Path

from assam import conformance_tools, target_tools

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "examples" / "targets"
RISCV = TARGETS / "riscv64-rv64im-v1.mapping.json"
CUSTOM = TARGETS / "custom-fpga-mini-v1.mapping.json"


class ListTablesTest(unittest.TestCase):
    def test_lists_every_bundled_table_in_name_order(self):
        rows = target_tools.list_tables(TARGETS)
        names = [row["file"] for row in rows]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(rows), 5)
        custom = next(r for r in rows if r["file"].startswith("custom"))
        self.assertEqual(custom["implemented"], 4)
        self.assertEqual(custom["uncovered"], 25)

    def test_rows_are_json_serializable(self):
        json.dumps(target_tools.list_tables(TARGETS))


class MnemonicDetailTest(unittest.TestCase):
    def test_implemented_mnemonic_shows_its_sequence(self):
        detail = target_tools.mnemonic_detail(target_tools.load_mapping(RISCV), "add")
        self.assertEqual(detail["mnemonic"], "add")
        self.assertTrue(detail["variants"][0]["sequence"])
        json.dumps(detail)

    def test_unsupported_mnemonic_shows_reason(self):
        detail = target_tools.mnemonic_detail(target_tools.load_mapping(CUSTOM), "mul")
        self.assertIn("unsupported", detail["variants"][0])

    def test_unknown_mnemonic_is_rejected(self):
        with self.assertRaises(KeyError):
            target_tools.mnemonic_detail(target_tools.load_mapping(RISCV), "beq_nope")


class DiffMappingsTest(unittest.TestCase):
    def test_same_table_has_no_difference(self):
        mapping = target_tools.load_mapping(RISCV)
        self.assertEqual(
            target_tools.diff_mappings(mapping, mapping),
            {"added": [], "removed": [], "changed": []},
        )

    def test_different_tables_name_the_changed_instructions(self):
        riscv = target_tools.load_mapping(RISCV)
        custom = target_tools.load_mapping(CUSTOM)
        result = target_tools.diff_mappings(riscv, custom)
        self.assertIn("mul", result["changed"])
        self.assertIn("const", result["changed"])


class TrapStatsTest(unittest.TestCase):
    def test_stats_count_expected_trap_kinds(self):
        cases = conformance_tools.load_dir()
        stats = conformance_tools.stats(cases)
        self.assertIn("by_trap", stats)
        expected = sum(
            1 for case in cases if case.data["expect"].get("trap") is not None
        )
        self.assertEqual(sum(stats["by_trap"].values()), expected)
        self.assertGreater(expected, 0)


if __name__ == "__main__":
    unittest.main()
