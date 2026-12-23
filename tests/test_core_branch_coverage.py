"""Core v1の分岐網羅の報告（branch_coverage）の検査。

期待値は手で追った実行経路から決める。両経路が通るケースと、片方だけのケースを確かめる。
"""

import unittest
from pathlib import Path

from assam.conformance_case import ConformanceCase
from assam.core_coverage import branch_coverage

# r1が2から0まで減るループ。brzは「まだ0でない」2回が分岐しない、最後の1回が分岐する
BOTH_PATHS = (
    "const r1, 2\n"
    "const r2, 18446744073709551615\n"
    "const r3, 1\n"
    "top:\n"
    "brz r1, end\n"
    "add r1, r1, r2\n"
    "brnz r3, top\n"
    "end:\n"
    "halt\n"
)

# r1が0なので、brzは必ず分岐する（分岐しなかった経路は通らない）
ONE_PATH = "const r1, 0\nbrz r1, end\nhalt\nend:\nhalt\n"


def _case(case_id: str, source: str) -> ConformanceCase:
    # {"責務": "テスト用の実行ケースを作る", "処理": ["Core v1のexecutionケースの形にする"], "引数": ["case_id: ケース名", "source: ソース"], "戻り値": ["ConformanceCase"], "副作用": [], "エラー": []}
    data = {
        "schema_version": 1,
        "id": case_id,
        "category": "execution",
        "profile": {"name": "core", "version": "1"},
        "description": "branch coverage test",
        "source": {"text": source},
        "environment": {"memory_bytes": 4096, "max_steps": 1000},
        "expect": {"status": "halted"},
    }
    return ConformanceCase(Path(f"{case_id}.json"), data)


class BranchCoverageTest(unittest.TestCase):
    def test_both_paths_of_a_branch_are_covered_in_one_case(self):
        report = branch_coverage([_case("both", BOTH_PATHS)])
        # brzは2回不成立・1回成立。brnzは常に成立するので不成立の経路だけ通っていない
        self.assertEqual(report["taken"], 2)
        self.assertEqual(report["not_taken"], 1)
        self.assertEqual(report["uncovered"], ["both:pc=5 brnz not_taken"])
        self.assertFalse(any("brz" in item for item in report["uncovered"]))

    def test_only_one_path_is_reported_as_uncovered(self):
        report = branch_coverage([_case("one", ONE_PATH)])
        self.assertEqual(report["taken"], 1)
        self.assertEqual(report["not_taken"], 0)
        self.assertEqual(report["uncovered"], ["one:pc=1 brz not_taken"])


if __name__ == "__main__":
    unittest.main()
