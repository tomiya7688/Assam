"""seedの再現報告（seed-repro）の検査。同じseedで同じ結果になること・CLIの終了コードを確かめる。"""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from assam import cli, core_seed_repro

ROOT = Path(__file__).resolve().parents[1]


class SeedReproTest(unittest.TestCase):
    def test_same_seed_gives_same_text_and_status(self):
        for seed in range(1, 6):
            with self.subTest(seed=seed):
                report = core_seed_repro.seed_repro(seed)
                self.assertEqual(
                    report,
                    {"seed": seed, "same_text": True, "same_status": True},
                )

    def test_report_has_exactly_the_documented_keys(self):
        report = core_seed_repro.seed_repro(7, length=10)
        self.assertEqual(set(report), {"seed", "same_text", "same_status"})

    def test_generation_is_deterministic_so_no_mismatch_can_arise(self):
        # 既存の生成が決定的なら、同じseedの2回の生成は必ず同じテキストになる
        for seed in range(1, 21):
            with self.subTest(seed=seed):
                self.assertEqual(core_seed_repro.seed_repro(seed)["same_text"], True)


class SeedReproCliTest(unittest.TestCase):
    def test_cli_exits_zero_when_all_seeds_match(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "assam.cli",
                "core",
                "seed-repro",
                "--seed",
                "1",
                "--count",
                "5",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 5)
        for offset, line in enumerate(lines):
            report = json.loads(line)
            self.assertEqual(report["seed"], 1 + offset)
            self.assertTrue(report["same_text"])
            self.assertTrue(report["same_status"])

    def test_cli_exits_one_when_a_seed_mismatches(self):
        mismatch = {"seed": 1, "same_text": False, "same_status": True}
        out = io.StringIO()
        with (
            mock.patch.object(core_seed_repro, "seed_repro", return_value=mismatch),
            redirect_stdout(out),
        ):
            code = cli.main(["core", "seed-repro", "--seed", "1", "--count", "2"])
        self.assertEqual(code, 1)
        self.assertEqual(len(out.getvalue().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
