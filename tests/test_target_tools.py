"""ターゲット対応表の概要(target-show)と展開(target-expand)の検査。

実在する対応表(riscv64・custom-fpga-mini)を使い、対応の範囲と展開の順序を確かめる。
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from assam import target_tools
from assam.translator.unsupported_error import UnsupportedCoreInstruction

ROOT = Path(__file__).resolve().parents[1]
RISCV = ROOT / "examples" / "targets" / "riscv64-rv64im-v1.mapping.json"
CUSTOM = ROOT / "examples" / "targets" / "custom-fpga-mini-v1.mapping.json"


class SummaryTest(unittest.TestCase):
    def test_riscv_implements_all_29(self):
        summary = target_tools.summary(target_tools.load_mapping(RISCV))
        self.assertEqual(summary["architecture"], "riscv64")
        self.assertEqual(summary["uncovered_core_instructions"], [])
        self.assertEqual(len(summary["implemented_core_instructions"]), 29)

    def test_custom_fpga_mini_reports_uncovered_with_reason(self):
        summary = target_tools.summary(target_tools.load_mapping(CUSTOM))
        self.assertEqual(
            sorted(summary["implemented_core_instructions"]),
            sorted(["const", "add", "and", "xor"]),
        )
        self.assertEqual(len(summary["uncovered_core_instructions"]), 25)
        self.assertIn("mul", summary["uncovered_core_instructions"])
        self.assertIn(
            "minimal custom target",
            summary["variants"]["mul"]["unsupported_reason"],
        )

    def test_summary_is_json_serializable(self):
        summary = target_tools.summary(target_tools.load_mapping(RISCV))
        json.dumps(summary)


class ExpandTest(unittest.TestCase):
    def test_riscv_expansion_keeps_source_order(self):
        mapping = target_tools.load_mapping(RISCV)
        rows = target_tools.expand_text(
            mapping, "const r2, 5\nconst r3, 9\nadd r1, r2, r3\nhalt\n"
        )
        indexes = [row["source_index"] for row in rows]
        self.assertEqual(indexes, sorted(indexes))
        self.assertEqual({row["source_index"] for row in rows}, {0, 1, 2, 3})
        self.assertIn("add", [row["opcode"] for row in rows])

    def test_frame_slots_are_rendered_as_base_plus_offset(self):
        mapping = target_tools.load_mapping(RISCV)
        rows = target_tools.expand_text(mapping, "const r2, 5\nhalt\n")
        stores = [row for row in rows if row["opcode"] == "sd_slot"]
        self.assertTrue(stores)
        self.assertRegex(stores[0]["operands"][0], r"^\[x8\+\d+\]$")

    def test_unsupported_instruction_is_reported_by_name(self):
        mapping = target_tools.load_mapping(CUSTOM)
        with self.assertRaises(UnsupportedCoreInstruction) as ctx:
            target_tools.expand_text(mapping, "const r2, 5\nmul r1, r2, r2\nhalt\n")
        self.assertIn("mul", str(ctx.exception))

    def test_cli_target_show_json(self):
        result = subprocess.run(
            [sys.executable, "-m", "assam.cli", "target-show", str(RISCV)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout)["profile"], "rv64im")


if __name__ == "__main__":
    unittest.main()
