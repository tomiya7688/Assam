"""Issue #8: 条件分岐が不成立のとき次の命令へ進むことの再現テスト(brz・brnz)。"""

import unittest

from assam.assembler import assemble
from assam.core_vm import CoreVM


def run(text):
    vm = CoreVM(assemble(text))
    return vm.run()


def reg(obs, n):
    return int(obs["registers"][n])


class BranchFallthroughTest(unittest.TestCase):
    def test_brz_not_taken_falls_through(self):
        # r1=1 なので brz は不成立。次の const r3, 5 が実行され、away は通らない
        text = "const r1, 1\nbrz r1, away\nconst r3, 5\nhalt\naway:\nhalt\n"
        obs = run(text)
        self.assertEqual(obs["status"], "halted")
        self.assertEqual(reg(obs, 3), 5)

    def test_brnz_not_taken_falls_through(self):
        # r1=0 なので brnz は不成立。次の const r3, 5 が実行され、away は通らない
        text = "const r1, 0\nbrnz r1, away\nconst r3, 5\nhalt\naway:\nhalt\n"
        obs = run(text)
        self.assertEqual(obs["status"], "halted")
        self.assertEqual(reg(obs, 3), 5)


if __name__ == "__main__":
    unittest.main()
