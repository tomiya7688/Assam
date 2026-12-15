"""L4のギャップ検査と乱数プログラムを参照実行器で比べる検査。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from l4_programs import GAP_PROGRAMS, MEMORY_BYTES
from l4_random import random_programs
from test_core_oracle import differences

from assam.core_parser import CoreParser
from assam.core_vm import CoreVM

# このモジュールの検査内容は次のとおりです。
# GAP_PROGRAMSと乱数プログラム(random_programs)を参照実行器と比べます。
# 乱数が届かないレジスタ範囲(r1〜r26)、分岐と間接jump、メモリ境界とtrapの副作用を確かめます。
MAX_STEPS = 20000
# ギャップ検査が少なくとも1回ずつ起こすべきtrap種別
REQUIRED_TRAP_KINDS = {
    "div_by_zero",
    "memory_out_of_range",
    "invalid_jump_target",
    "unknown_helper",
    "explicit",
}


# {"責務": "Coreテキストを既定のメモリ量でCoreVMに実行し、観測を返す", "処理": ["テキストを解析する", "CoreVMを作って実行する", "観測dictを返す"], "引数": ["text: Core v1 text"], "戻り値": ["観測dict(status, registers, memory_sha256, trap(trap時のみ))"], "副作用": [], "エラー": ["Coreの検査違反はValueError"]}
def _observe(text):
    return CoreVM(
        CoreParser().parse(text), memory_bytes=MEMORY_BYTES, max_steps=10000
    ).run()


class L4GapTest(unittest.TestCase):
    # {"責務": "L4のギャップ検査と乱数プログラムが参照実行器と一致することを確かめる", "処理": ["テストメソッドを実行する"], "フィールド": [], "副作用": [], "エラー": []}

    def test_gap_and_random_programs_match_oracle(self):
        # {"責務": "GAP_PROGRAMSとrandom_programs()の各プログラムが参照実行器と一致することを確かめる", "処理": ["各プログラムをsubTestで比べる", "差分が空であることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["差分があればassertion失敗"]}
        programs = {**GAP_PROGRAMS, **random_programs()}
        for name, text in programs.items():
            with self.subTest(program=name):
                self.assertEqual(differences(text, max_steps=MAX_STEPS), [])

    def test_gap_programs_cover_halt_and_required_trap_kinds(self):
        # {"責務": "GAP_PROGRAMSが停止とすべてのtrap種別を実際に起こすことを確かめる(空振り防止)", "処理": ["各プログラムを実行し、status・trap種別を集める", "必要な種別が欠けていないか見る"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["欠けていればassertion失敗"]}
        statuses = set()
        kinds = set()
        for text in GAP_PROGRAMS.values():
            observed = _observe(text)
            statuses.add(observed["status"])
            if observed["status"] == "trapped":
                kinds.add(observed["trap"]["kind"])
        self.assertIn("halted", statuses)
        self.assertEqual(REQUIRED_TRAP_KINDS - kinds, set())

    def test_register_range_all_leaves_r1_to_r26_nonzero(self):
        # {"責務": "register_range_allがr1〜r26すべてに値を残して停止することを確かめる", "処理": ["プログラムを実行する", "r1〜r26の非0の数を数える"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["停止しない、または非0が26個でなければassertion失敗"]}
        observed = _observe(GAP_PROGRAMS["register_range_all"])
        self.assertEqual(observed["status"], "halted")
        values = [int(v) for v in observed["registers"][1:27]]
        self.assertEqual(sum(1 for v in values if v != 0), 26)


if __name__ == "__main__":
    unittest.main()
