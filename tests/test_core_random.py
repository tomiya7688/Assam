"""乱数プログラム生成（random）・期待値つきケース化・失敗の縮小（shrink）の検査。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from assam import core_random
from assam.conformance_case import ConformanceCase
from assam.conformance_runner import ConformanceRunner
from assam.core_parser import CoreParser
from assam.instruction_set import InstructionSet

ROOT = Path(__file__).resolve().parents[1]


class GeneratorTest(unittest.TestCase):
    def test_same_seed_gives_the_same_program(self):
        self.assertEqual(
            core_random.random_program(42, 40), core_random.random_program(42, 40)
        )

    def test_different_seeds_give_different_programs(self):
        self.assertNotEqual(
            core_random.random_program(1, 40), core_random.random_program(2, 40)
        )

    def test_programs_parse_and_use_only_basis_and_trap_hcall(self):
        basis = set(InstructionSet().core_v1_definitions())
        for seed in range(300, 340):
            text = core_random.random_program(seed, 40)
            program = CoreParser().parse(text)
            for ins in program.instructions:
                self.assertIn(ins.opcode, basis, f"seed {seed}")


class RandomCaseTest(unittest.TestCase):
    def test_generated_case_passes_the_conformance_runner(self):
        data = core_random.random_case(1003, "random-1003")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "random-1003.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            case = ConformanceCase.load(path)
            result = ConformanceRunner().run_case(case)
        self.assertEqual(result["status"], "passed")


class ShrinkTest(unittest.TestCase):
    def test_shrinks_a_trap_to_a_small_program_that_keeps_it(self):
        text = core_random.random_program(1003, 40)
        predicate = core_random.observation_predicate(trap="div_by_zero")
        small = core_random.shrink(text, predicate)
        self.assertTrue(predicate(small))
        self.assertLess(len(small.splitlines()), len(text.splitlines()) // 4)

    def test_shrunk_lines_are_a_subsequence_of_the_original(self):
        text = core_random.random_program(1003, 40)
        small = core_random.shrink(
            text, core_random.observation_predicate(status="trapped")
        )
        original = iter(text.splitlines())
        self.assertTrue(all(line in original for line in small.splitlines()))

    def test_original_that_does_not_fail_is_rejected(self):
        text = "const r1, 1\nhalt\n"
        with self.assertRaises(ValueError):
            core_random.shrink(
                text, core_random.observation_predicate(status="trapped")
            )

    def test_broken_syntax_counts_as_not_failing(self):
        # 行を消して構文が壊れる候補は、失敗を保つとみなさない
        text = "const r1, 0\nbrz r1, t0\nt0:\nhalt\n"
        predicate = core_random.observation_predicate(status="halted")
        small = core_random.shrink(text, predicate)
        self.assertTrue(predicate(small))


class CliTest(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "assam.cli", "core", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def test_random_text_matches_the_library(self):
        self.assertEqual(
            self._run("random", "--seed", "1003", "--length", "40"),
            core_random.random_program(1003, 40),
        )

    def test_random_as_case_is_json(self):
        case = json.loads(self._run("random", "--seed", "7", "--as-case", "rnd-7"))
        self.assertEqual(case["id"], "rnd-7")


if __name__ == "__main__":
    unittest.main()
