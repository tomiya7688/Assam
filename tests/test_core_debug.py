"""Core v1の観察ツール（watch・until・compare）の検査。

期待する値は手で計算した結果と、既存のCoreVMの観測から決める。
"""

import subprocess
import sys
import unittest
from pathlib import Path

from assam import core_tools

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = "const r2, 5\nconst r3, 9\nadd r1, r2, r3\nhalt\n"


class WatchTest(unittest.TestCase):
    def test_records_each_change_of_the_register(self):
        changes = core_tools.watch(SAMPLE, 1)
        self.assertEqual(changes, [{"step": 2, "pc": 2, "before": "0", "after": "14"}])

    def test_records_repeated_changes_in_order(self):
        source = "const r1, 1\nconst r1, 2\nconst r1, 2\nhalt\n"
        changes = core_tools.watch(source, 1)
        self.assertEqual([c["after"] for c in changes], ["1", "2"])
        self.assertEqual([c["pc"] for c in changes], [0, 1])

    def test_register_out_of_range_is_rejected(self):
        with self.assertRaises(ValueError):
            core_tools.watch(SAMPLE, 32)


class UntilTest(unittest.TestCase):
    def test_stops_at_the_first_arrival(self):
        result = core_tools.run_until_pc(SAMPLE, 2)
        self.assertTrue(result["hit"])
        self.assertEqual(result["steps"], 2)

    def test_unreached_instruction_reports_not_hit(self):
        source = "const r1, 1\nhalt\nconst r2, 2\nhalt\n"
        result = core_tools.run_until_pc(source, 2)
        self.assertFalse(result["hit"])

    def test_pc_outside_the_program_is_rejected(self):
        with self.assertRaises(ValueError):
            core_tools.run_until_pc(SAMPLE, 4)


class CompareTest(unittest.TestCase):
    def test_identical_programs_are_the_same(self):
        result = core_tools.compare_observations(SAMPLE, SAMPLE)
        self.assertTrue(result["same"])
        self.assertEqual(result["registers"], [])

    def test_a_different_register_is_named_by_index(self):
        other = SAMPLE.replace("add r1", "add r4")
        result = core_tools.compare_observations(SAMPLE, other)
        self.assertFalse(result["same"])
        self.assertEqual(result["registers"], [1, 4])
        self.assertEqual(result["differences"], ["registers"])

    def test_halt_against_trap_differs_in_status(self):
        trapping = "const r2, 1\nconst r3, 0\ndivu r1, r2, r3\nhalt\n"
        result = core_tools.compare_observations(SAMPLE, trapping)
        self.assertIn("status", result["differences"])


class CompareCliTest(unittest.TestCase):
    def test_exit_code_is_one_when_observations_differ(self):
        tmp = Path(self._tmp())
        a, b = tmp / "a.core", tmp / "b.core"
        a.write_text(SAMPLE, encoding="utf-8")
        b.write_text(SAMPLE.replace("add r1", "add r4"), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "assam.cli", "core", "compare", str(a), str(b)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)

    def _tmp(self):
        import tempfile

        return tempfile.mkdtemp()


if __name__ == "__main__":
    unittest.main()
