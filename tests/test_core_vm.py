"""Core v1参照VM(WP-B4)の単体テスト: 命令意味・trap・境界値・原子性・観測形式。"""

import hashlib
import unittest

from assam.assembler import assemble
from assam.core_parser import CoreParser
from assam.core_program_check import CoreProgramValidator
from assam.core_vm import CoreVM
from assam.instruction_set import InstructionSet
from assam.ir import Immediate, Instruction, Program, Register, Symbol

M = 2**64
MAX = M - 1


def run(text, **env):
    # 派生命令(beq・slt等)を含みうるので、アセンブラを通して基底のProgramにする
    vm = CoreVM(assemble(text), **env)
    return vm, vm.run()


def reg(obs, n):
    return int(obs["registers"][n])


class ArithmeticTest(unittest.TestCase):
    def check(self, op, a, b, expected):
        text = f"const r1, {a}\nconst r2, {b}\n{op} r3, r1, r2\nhalt\n"
        _, obs = run(text)
        self.assertEqual(obs["status"], "halted", op)
        self.assertEqual(reg(obs, 3), expected % M, (op, a, b))

    def test_wrapping_add_and_mul(self):
        self.check("add", MAX, 1, 0)
        self.check("mul", 2**63, 2, 0)
        # 減算はCore命令ではない(PRO-27)。-1との乗算と加算で書く(test_core_decomposition参照)

    def test_high_multiplication(self):
        self.check("mulhu", MAX, MAX, MAX - 1)  # (2^64-1)^2 >> 64
        self.check("mulhs", -1, -1, 0)  # (-1)*(-1)=1 の上位64bit
        self.check("mulhs", -2, 2**62, -1)  # -2^63 の上位64bit = -1

    def test_unsigned_and_signed_division(self):
        self.check("divu", 7, 2, 3)
        self.check("remu", 7, 2, 1)
        self.check("divs", -7, 2, -3)  # 0方向へ丸める
        self.check("rems", -7, 2, -1)  # 符号は被除数と同じ
        self.check("divs", -7, -2, 3)
        self.check("rems", 7, -2, 1)
        self.check("divs", 2**63, MAX, 2**63)  # MIN / -1 = MIN（trapしない）
        self.check("rems", 2**63, MAX, 0)  # MIN % -1 = 0

    def test_bitwise_and_shifts_use_low_six_bits(self):
        self.check("and", 0b1100, 0b1010, 0b1000)
        self.check("xor", 0b1100, 0b1010, 0b0110)
        self.check("shl", 1, 64 + 3, 8)  # 量は & 63
        self.check("shr", 2**63, 63, 1)
        self.check("sar", 2**63, 63, MAX)  # 符号を保つ

    def test_comparisons(self):
        self.check("slt", MAX, 0, 1)  # -1 < 0（符号付き）
        self.check("sltu", MAX, 0, 0)  # 符号なしでは大きい

    def test_const_range(self):
        _, obs = run("const r1, -1\nconst r3, 18446744073709551615\nhalt\n")
        self.assertEqual(reg(obs, 1), MAX)
        self.assertEqual(reg(obs, 3), MAX)
        _, obs = run("const r1, -9223372036854775808\nhalt\n")
        self.assertEqual(reg(obs, 1), 2**63)


class RegisterAndTrapTest(unittest.TestCase):
    def test_r0_reads_zero_and_discards_writes(self):
        _, obs = run("const r0, 99\nadd r1, r0, r0\nhalt\n")
        self.assertEqual(reg(obs, 0), 0)
        self.assertEqual(reg(obs, 1), 0)

    def test_div_by_zero_trap_has_no_side_effects(self):
        text = "const r1, 5\nconst r2, 0\nconst r3, 9\ndivu r3, r1, r2\nhalt\n"
        _, obs = run(text)
        self.assertEqual(obs["status"], "trapped")
        self.assertEqual(obs["trap"], {"kind": "div_by_zero", "pc": 3})
        self.assertEqual(reg(obs, 3), 9)

    def test_explicit_trap_and_helper_is_unregistered(self):
        _, obs = run("trap 4294967295\n")
        self.assertEqual(obs["trap"], {"kind": "explicit", "pc": 0, "code": 4294967295})
        _, obs = run("hcall 7\nhalt\n")
        self.assertEqual(obs["trap"], {"kind": "unknown_helper", "pc": 0, "id": 7})

    def test_fall_off_end_is_invalid_jump_target(self):
        _, obs = run("const r1, 1\n")
        self.assertEqual(
            obs["trap"], {"kind": "invalid_jump_target", "pc": 0, "target": "1"}
        )

    def test_empty_program_traps_at_entry(self):
        obs = CoreVM(Program([], {}, InstructionSet.core_v1_profile_marker())).run()
        self.assertEqual(obs["trap"]["kind"], "invalid_jump_target")


class MemoryTest(unittest.TestCase):
    def test_little_endian_store_and_extension(self):
        text = (
            "const r1, 255\nconst r2, 16\n"
            "st8 r1, r2, 0\nld8u r3, r2, 0\nld8s r4, r2, 0\n"
            "const r5, 4294967295\nst32 r5, r2, 4\nld32s r6, r2, 4\nld32u r7, r2, 4\n"
            "halt\n"
        )
        _, obs = run(text, memory_bytes=64)
        self.assertEqual(reg(obs, 3), 255)
        self.assertEqual(reg(obs, 4), MAX)  # 符号拡張
        self.assertEqual(reg(obs, 6), MAX)
        self.assertEqual(reg(obs, 7), 2**32 - 1)

    def test_unaligned_access_is_allowed(self):
        text = "const r1, -1\nconst r2, 3\nst64 r1, r2, 0\nld64 r3, r2, 0\nhalt\n"
        _, obs = run(text, memory_bytes=16)
        self.assertEqual(reg(obs, 3), MAX)

    def test_wrapped_base_plus_offset_addresses_zero(self):
        text = "const r1, -1\nld8u r2, r1, 1\nhalt\n"  # rbase=2^64-1, off=1 -> ea=0
        _, obs = run(text, memory_bytes=16)
        self.assertEqual(obs["status"], "halted")
        self.assertEqual(reg(obs, 2), 0)

    def test_out_of_range_and_wrap_trap_without_partial_write(self):
        text = "const r1, 7\nconst r2, 14\nst32 r1, r2, 0\nhalt\n"  # [14,18) > 16
        vm, obs = run(text, memory_bytes=16)
        self.assertEqual(
            obs["trap"],
            {"kind": "memory_out_of_range", "pc": 2, "address": "14", "width": 4},
        )
        self.assertEqual(vm.memory.data[14:16], bytearray(2))  # 一部だけ書かない

        text = "const r1, -1\nld64 r2, r1, 1\nhalt\n"  # ea=0 は有効、ea+8は範囲内
        _, obs = run(text, memory_bytes=16)
        self.assertEqual(obs["status"], "halted")
        text = "const r1, -2\nld64 r2, r1, 10\nhalt\n"  # ea=2^64-2+10 -> 8、範囲内
        _, obs = run(text, memory_bytes=16)
        self.assertEqual(obs["status"], "halted")
        text = "const r1, -1\nld16u r2, r1, 16\nhalt\n"  # ea=15、end=17 > 16
        _, obs = run(text, memory_bytes=16)
        self.assertEqual(obs["trap"]["kind"], "memory_out_of_range")

    def test_segments_are_placed_and_validated(self):
        seg = [{"offset": 2, "hex": "0102"}]
        text = "const r1, 2\nld16u r2, r1, 0\nhalt\n"
        _, obs = run(text, memory_bytes=8, segments=seg)
        self.assertEqual(reg(obs, 2), 0x0201)
        with self.assertRaisesRegex(ValueError, "core.load.segment_out_of_range"):
            CoreVM(
                CoreParser().parse("halt\n"),
                memory_bytes=4,
                segments=[{"offset": 3, "hex": "0102"}],
            )
        with self.assertRaisesRegex(ValueError, "core.load.segment_overlap"):
            CoreVM(
                CoreParser().parse("halt\n"),
                memory_bytes=8,
                segments=[{"offset": 0, "hex": "01"}, {"offset": 0, "hex": "02"}],
            )


class ControlTest(unittest.TestCase):
    def test_branches_both_paths(self):
        text = (
            "const r1, 1\nconst r2, 2\n"
            "slt r3, r1, r2\nbne r3, r0, lt\nconst r3, 111\nhalt\n"
            "lt:\nconst r3, 222\nhalt\n"
        )
        _, obs = run(text)
        self.assertEqual(reg(obs, 3), 222)

    def test_untaken_branch_has_no_side_effect(self):
        text = "const r1, 1\nconst r2, 1\nbne r1, r2, away\nconst r3, 5\nhalt\naway:\nhalt\n"
        _, obs = run(text)
        self.assertEqual(reg(obs, 3), 5)

    def test_signed_and_unsigned_branch_predicates(self):
        # 無符号: sltu(MAX,1)=0 なので分岐しない。符号付き: slt(-1,1)=1 なので分岐する
        text = "const r1, -1\nconst r2, 1\nsltu r4, r1, r2\nbne r4, r0, bad\nslt r5, r1, r2\nbeq r5, r0, bad\nconst r3, 7\nhalt\nbad:\nconst r3, 9\nhalt\n"
        _, obs = run(text)
        self.assertEqual(reg(obs, 3), 7)  # 符号なし大きい、符号付き負数

    def test_jal_and_jr_call_return(self):
        text = "jal r31, f\nconst r4, 1\nhalt\nf:\nconst r5, 2\njr r31\n"
        _, obs = run(text)
        self.assertEqual(obs["status"], "halted")
        self.assertEqual(reg(obs, 4), 1)
        self.assertEqual(reg(obs, 5), 2)
        self.assertEqual(reg(obs, 31), 1)

    def test_jr_out_of_range_and_link_past_end(self):
        _, obs = run("const r1, 5\njr r1\nhalt\n")
        self.assertEqual(
            obs["trap"], {"kind": "invalid_jump_target", "pc": 1, "target": "5"}
        )
        # 末尾のjalが書く値は命令数(3)で、jrで戻ると無効なindexとしてtrap
        text = "brz r0, s\nh:\njr r31\ns:\njal r31, h\n"
        _, obs = run(text)
        self.assertEqual(
            obs["trap"], {"kind": "invalid_jump_target", "pc": 1, "target": "3"}
        )

    def test_jal_r0_is_a_plain_jump(self):
        _, obs = run("jal r0, t\nhalt\nt:\nconst r1, 3\nhalt\n")
        self.assertEqual(reg(obs, 1), 3)
        self.assertEqual(reg(obs, 0), 0)

    def test_step_limit_is_not_a_trap(self):
        _, obs = run("loop:\nbeq r0, r0, loop\n", max_steps=10)
        self.assertEqual(obs["status"], "limit")
        self.assertNotIn("trap", obs)
        _, obs = run("halt\n", max_steps=1)
        self.assertEqual(obs["status"], "halted")


class ObservationAndValidationTest(unittest.TestCase):
    def test_observation_fields_and_digest(self):
        vm, obs = run("const r1, 3\nhalt\n", memory_bytes=4)
        self.assertEqual(set(obs), {"status", "registers", "memory_sha256"})
        self.assertEqual(len(obs["registers"]), 32)
        self.assertEqual(obs["memory_sha256"], hashlib.sha256(bytes(4)).hexdigest())

    def test_validator_rejects_bad_ir(self):
        marker = InstructionSet.core_v1_profile_marker()
        bad = [
            Program(
                [Instruction("add", (Register(1), Register(2)))], {}, marker
            ),  # operand count
            Program(
                [Instruction("const", (Register(1), Register(2)))], {}, marker
            ),  # kind
            Program(
                [Instruction("mov", (Register(32), Register(1)))], {}, marker
            ),  # range
            Program([Instruction("jump", (Symbol("nope"),))], {}, marker),  # label
            Program([Instruction("halt", ())], {"x": 5}, marker),  # label range
            Program([Instruction("trap", (Immediate(-1),))], {}, marker),  # trap range
            Program([Instruction("nosuch", ())], {}, marker),
        ]
        for program in bad:
            with self.subTest(program=program):
                with self.assertRaises(ValueError):
                    CoreProgramValidator().check(program)

    def test_validator_accepts_parser_output_and_rejects_full_profile(self):
        CoreProgramValidator().check(CoreParser().parse("const r1, 1\nhalt\n"))
        with self.assertRaises(ValueError):
            CoreProgramValidator().check(
                Program([Instruction("push", (Register(1),))], {}, None)
            )


if __name__ == "__main__":
    unittest.main()
