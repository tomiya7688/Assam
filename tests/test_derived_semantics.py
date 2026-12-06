"""派生命令の展開結果を、Pythonの64bit演算の基準と突き合わせる検査。

派生命令(sub・or・not・mov・sltu・slt・seq・sar・remu・rems・分岐系)を assemble で基底に展開し、
CoreVMで実行した結果が、Pythonで直接計算した値と一致することを、固定シードの乱数と境界値で確かめる。
"""

import random
import unittest

from assam.core_tools import run_assembled

MOD = 1 << 64
BOUNDARY = [0, 1, 2, 63, 64, 65, (1 << 63) - 1, 1 << 63, MOD - 1, MOD - 2]


# {"責務": "64bitの値を符号つきにする", "処理": ["2の補数として解釈"], "引数": ["v: 整数"], "戻り値": ["符号つき整数"], "副作用": [], "エラー": []}
def _s(v):
    v %= MOD
    return v - MOD if v >> 63 else v


# {"責務": "乱数と境界値の組を作る(固定シード)", "処理": ["境界値どうしの組と、乱数の組を並べる"], "引数": ["count: 乱数の組の数"], "戻り値": ["(a, b)の一覧"], "副作用": [], "エラー": []}
def _pairs(count=120):
    rng = random.Random(20261206)
    pairs = [(a, b) for a in BOUNDARY for b in BOUNDARY]
    for _ in range(count):
        pairs.append((rng.randrange(MOD), rng.randrange(MOD)))
    return pairs


class DerivedSemanticsTest(unittest.TestCase):
    def _regs(self, body, a, b):
        source = f"const r2, {_s(a)}\nconst r3, {_s(b)}\n{body}\nhalt\n"
        observation = run_assembled(source, max_steps=2000)
        self.assertEqual(observation["status"], "halted", source)
        return [int(r) % MOD for r in observation["registers"]]

    def test_sltu_slt_seq_match_python(self):
        for a, b in _pairs():
            regs = self._regs("sltu r1, r2, r3\nslt r4, r2, r3\nseq r5, r2, r3", a, b)
            self.assertEqual(regs[1], int(a < b), (a, b))
            self.assertEqual(regs[4], int(_s(a) < _s(b)), (a, b))
            self.assertEqual(regs[5], int(a == b), (a, b))

    def test_sar_matches_python_arithmetic_shift(self):
        for a, b in _pairs(60):
            regs = self._regs("sar r1, r2, r3", a, b)
            expected = (_s(a) >> (b & 63)) % MOD
            self.assertEqual(regs[1], expected, (a, b))

    def test_sub_or_not_mov_match_python(self):
        for a, b in _pairs(60):
            regs = self._regs(
                "sub r1, r2, r3\nor r4, r2, r3\nnot r5, r2\nmov r6, r3", a, b
            )
            self.assertEqual(regs[1], (a - b) % MOD, (a, b))
            self.assertEqual(regs[4], a | b, (a, b))
            self.assertEqual(regs[5], (~a) % MOD, (a, b))
            self.assertEqual(regs[6], b, (a, b))

    def test_remu_rems_match_python_for_nonzero_divisor(self):
        for a, b in _pairs(60):
            if b == 0:
                continue
            regs = self._regs("remu r1, r2, r3\nrems r4, r2, r3", a, b)
            self.assertEqual(regs[1], a % b, (a, b))
            sa, sb = _s(a), _s(b)
            quotient = abs(sa) // abs(sb)
            if (sa < 0) != (sb < 0):
                quotient = -quotient
            self.assertEqual(regs[4], (sa - quotient * sb) % MOD, (a, b))

    def test_division_by_zero_traps_through_expansion(self):
        observation = run_assembled(
            "const r2, 7\nconst r3, 0\nremu r1, r2, r3\nhalt\n", max_steps=100
        )
        self.assertEqual(observation["status"], "trapped")

    def test_branches_match_python_comparisons(self):
        cases = [
            ("beq", lambda a, b: a == b, False),
            ("bne", lambda a, b: a != b, False),
            ("blt", lambda a, b: _s(a) < _s(b), True),
            ("bge", lambda a, b: _s(a) >= _s(b), True),
            ("bltu", lambda a, b: a < b, False),
            ("bgeu", lambda a, b: a >= b, False),
        ]
        for opcode, predicate, _signed in cases:
            for a, b in _pairs(20):
                body = f"{opcode} r2, r3, yes\nconst r1, 0\nhalt\nyes:\nconst r1, 1"
                regs = self._regs(body, a, b)
                self.assertEqual(regs[1], int(predicate(a, b)), (opcode, a, b))


if __name__ == "__main__":
    unittest.main()
