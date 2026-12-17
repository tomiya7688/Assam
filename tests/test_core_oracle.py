"""CoreVM と独立した参照実行器(core_oracle)の差分検査。

乱数プログラム(固定シード)を両方で実行し、status・レジスタ・メモリのハッシュ・trap種別が一致することを確かめる。
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core_oracle import run as oracle_run  # noqa: E402
from l4_random import MEMORY_BYTES, random_programs  # noqa: E402

from assam.core_parser import CoreParser  # noqa: E402
from assam.core_vm import CoreVM  # noqa: E402


# {"責務": "1つのテキストをCoreVMと参照実行器で実行し、観測を比べる", "処理": ["CoreVMで実行しtrap種別を取り出す", "参照実行器で実行する", "一致しなければ差分を返す"], "引数": ["text: Core v1 text", "max_steps: 上限", "vm_class: 検査するVMの実装", "helpers: CoreVMへ渡す登録helper番号(既定None=登録なし)"], "戻り値": ["不一致の説明の一覧(空なら一致)"], "副作用": [], "エラー": []}
def differences(text, max_steps=20000, vm_class=CoreVM, helpers=None):
    observed = vm_class(
        CoreParser().parse(text),
        memory_bytes=MEMORY_BYTES,
        max_steps=max_steps,
        **({} if helpers is None else {"helpers": helpers}),
    ).run()
    expected = oracle_run(text, memory_bytes=MEMORY_BYTES, max_steps=max_steps)
    actual = {
        "status": observed["status"],
        "registers": observed["registers"],
        "memory_sha256": observed["memory_sha256"],
        "trap_kind": observed.get("trap", {}).get("kind"),
    }
    return [key for key in expected if expected[key] != actual[key]]


class ShiftMaskMutant(CoreVM):
    # {"責務": "検査が誤りを見つけるかを確かめるための故意の誤り実装(shlのシフト量を5bitで切る)", "処理": ["shlだけ差し替える"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def _build_handlers(self):
        table = super()._build_handlers()
        table["shl"] = lambda i: self._mutant_shl(i)
        return table

    # {"責務": "誤りのshl(シフト量を31で切る)", "処理": ["値を読みシフトする", "次の命令を返す"], "引数": ["i: 命令"], "戻り値": ["次のpc"], "副作用": ["レジスタを書く"], "エラー": []}
    def _mutant_shl(self, i):
        a = self._value(i.operands[1])
        b = self._value(i.operands[2])
        self._set(i.operands[0], (a << (b & 31)) % (1 << 64))
        return self._next(i)


class OracleDifferentialTest(unittest.TestCase):
    def test_detects_a_planted_bug(self):
        # 検査が空振りしていないこと: 故意の誤り実装は、乱数プログラムのどれかで差が出る
        text = "const r1, 1\nconst r2, 40\nshl r3, r1, r2\nhalt\n"
        self.assertNotEqual(differences(text, vm_class=ShiftMaskMutant), [])
        found = [
            name
            for name, t in random_programs(count=300, first=1000).items()
            if differences(t, vm_class=ShiftMaskMutant)
        ]
        self.assertTrue(found)

    def test_longer_programs_agree(self):
        for name, text in random_programs(count=60, first=5000).items():
            with self.subTest(program=name):
                self.assertEqual(differences(text, max_steps=50000), [])

    def test_random_programs_agree_with_oracle(self):
        programs = random_programs(count=300, first=1000)
        statuses = set()
        for name, text in programs.items():
            with self.subTest(program=name):
                self.assertEqual(differences(text), [])
                statuses.add(oracle_run(text, memory_bytes=MEMORY_BYTES)["status"])
        # 停止・trapの両方が実際に起きていること(検査が空振りしていない証拠)
        self.assertIn("halted", statuses)
        self.assertIn("trapped", statuses)

    def test_step_limit_agrees(self):
        text = "const r2, 1\nt0:\nadd r1, r1, r2\nbrz r0, t0\nhalt\n"
        self.assertEqual(differences(text, max_steps=50), [])
        self.assertEqual(oracle_run(text, max_steps=50)["status"], "limit")


if __name__ == "__main__":
    unittest.main()
