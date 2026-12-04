"""ABIの入口が予約資源へ引数を移す順序(assam/translator/entry.py)の検査。

各ターゲットの表から、枠・memory_base・memory_limit が正しい引数レジスタから移されることを確かめる。
移し先が後の引数を上書きする並びは拒否されることも確かめる。
"""

import unittest
from pathlib import Path

from assam.translator import TargetMappingLoader
from assam.translator.entry import ENTRY_KEYS, entry_moves, trap_helper_moves

TARGETS = Path(__file__).resolve().parents[1] / "examples/targets"


class EntryMovesTest(unittest.TestCase):
    def moves_of(self, name):
        mapping = TargetMappingLoader().load(TARGETS / name)
        return entry_moves(mapping.target, mapping.resources.abi)

    def test_x86_64_sysv_moves_arguments_into_frame_memory_base_and_limit(self):
        self.assertEqual(
            self.moves_of("x86-64-sysv-v1.mapping.json"),
            [
                ("frame", "rbp", "rdi"),
                ("memory_base", "r14", "rsi"),
                ("memory_limit", "r15", "rdx"),
            ],
        )

    def test_aarch64_moves_arguments_from_x0_to_x2(self):
        self.assertEqual(
            self.moves_of("aarch64-a64-v1.mapping.json"),
            [
                ("frame", "x27", "x0"),
                ("memory_base", "x26", "x1"),
                ("memory_limit", "x28", "x2"),
            ],
        )

    def test_riscv64_moves_arguments_from_a0_to_a2(self):
        self.assertEqual(
            self.moves_of("riscv64-rv64im-v1.mapping.json"),
            [
                ("frame", "x8", "x10"),
                ("memory_base", "x9", "x11"),
                ("memory_limit", "x3", "x12"),
            ],
        )

    def test_powerpc64_moves_arguments_from_r3_to_r5(self):
        self.assertEqual(
            self.moves_of("powerpc64-elfv2-v1.mapping.json"),
            [
                ("frame", "r30", "r3"),
                ("memory_base", "r31", "r4"),
                ("memory_limit", "r13", "r5"),
            ],
        )

    def test_a_move_that_would_overwrite_a_later_argument_is_refused(self):
        # frameをrsi(後の引数)へ置くと、memory_baseの引数rsiを壊す
        target = {"architecture": "x86-64", "profile": "sysv-amd64"}
        with self.assertRaisesRegex(ValueError, "overwrite"):
            entry_moves(
                target, {"frame": "rsi", "memory_base": "r14", "memory_limit": "r15"}
            )

    def test_missing_abi_key_is_refused(self):
        target = {"architecture": "x86-64", "profile": "sysv-amd64"}
        with self.assertRaisesRegex(ValueError, "lacks"):
            entry_moves(target, {"frame": "rbp", "memory_base": "r14"})

    def test_keys_are_in_argument_order(self):
        self.assertEqual(ENTRY_KEYS, ("frame", "memory_base", "memory_limit"))


class TrapHelperMovesTest(unittest.TestCase):
    def test_x86_64_moves_the_trap_id_from_rdi_to_rax(self):
        self.assertEqual(
            trap_helper_moves({"architecture": "x86-64", "profile": "sysv-amd64"}),
            [("rax", "rdi")],
        )

    def test_targets_whose_first_argument_is_the_return_register_need_no_move(self):
        for target in (
            {"architecture": "aarch64", "profile": "linux-a64"},
            {"architecture": "riscv64", "profile": "rv64im"},
            {"architecture": "powerpc64", "profile": "elfv2"},
        ):
            with self.subTest(target=target["architecture"]):
                self.assertEqual(trap_helper_moves(target), [])

    def test_unknown_target_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no return convention"):
            trap_helper_moves({"architecture": "toy", "profile": "v1"})


if __name__ == "__main__":
    unittest.main()
