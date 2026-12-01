"""枠方式の対応表を、OSSのエミュレータ(Unicorn)で実行してCoreVMと比べる検査(L4、エミュレータ版)。

- ARM64: 対応表の展開を、Keystone(OSSのアセンブラ)で組んで実行する。
- RISC-V: 組立器が無いので、この検査の中で必要な命令だけを符号化する(表の論理を見るための最小限)。
- PowerPC64: Unicornは64bit PowerPCを実行できない(nopでも例外)。ここでは検査せず、理由を残す。

unicornとkeystoneはこの検査だけが使う任意の依存。無い環境ではskipする(リポジトリの実行依存は標準ライブラリのみ)。
メモリ命令は guest 番地を memory_base で割り付けて、範囲外と折返しのtrapも比べる。
"""

import hashlib
import re
import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.core_vm import CoreVM
from assam.translator import MappingExpander, TargetMappingLoader
from assam.translator.expanded import FrameSlot
from l4_programs import MEMORY_BYTES, PROGRAMS, SLOTS, vm_view

try:
    import unicorn
    import keystone
except ImportError:  # 任意の依存が無い環境では検査しない
    unicorn = None
    keystone = None

ROOT = Path(__file__).resolve().parents[1]
CODE, FRAME, GUEST = 0x100000, 0x200000, 0x300000
FRAME_BASE = FRAME + 0x100  # 枠の基底(Core r1の番地)。-8・-16はその手前
MASK64 = (1 << 64) - 1


def _label(name: str) -> str:
    # 局所ラベルはL<n>.を_に、Coreラベルはc_接頭辞にする(asの名前として安全にする)
    if re.match(r"L\d+\.", name):
        return name.replace(".", "_")
    return "c_" + name


def _reg_number(name: str) -> int:
    return int(name[1:])


def _instruction_items(program, expander):
    """Coreの命令ごとに展開し、Coreラベルを命令の先頭へ置いた項目の列にする。"""
    positions: dict[int, list[str]] = {}
    for name, position in program.labels.items():
        positions.setdefault(position, []).append(name)
    items = []
    for index, instruction in enumerate(program.instructions):
        items.extend(("label", name) for name in positions.get(index, []))
        items.extend(expander.expand_instruction(instruction, index))
    items.extend(("label", name) for name in positions.get(len(program.instructions), []))
    return items


def _run_vm(program):
    return vm_view(CoreVM(program, memory_bytes=MEMORY_BYTES, segments=[], max_steps=10_000).run())


@unittest.skipUnless(unicorn is not None and keystone is not None, "L4 emulator check needs unicorn and keystone")
class Arm64EmulatedTest(unittest.TestCase):
    # {"責務": "ARM64の表の展開を組んでUnicornで実行し、CoreVMの観測と一致することを検査する", "処理": ["Coreプログラムを展開し、ARM64の命令列にする", "Keystoneで組む", "Unicornで実行", "trap番号・レジスタ・メモリのsha256を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_run_matches_core_vm(self):
        from unicorn.arm64_const import UC_ARM64_REG_X16, UC_ARM64_REG_X26, UC_ARM64_REG_X27, UC_ARM64_REG_X28
        mapping = TargetMappingLoader().load(ROOT / "examples/targets/aarch64-a64-v1.mapping.json")
        expander = MappingExpander(mapping)
        ks = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)
        for name, text in PROGRAMS.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = _run_vm(program)
                lines = [_arm64_line(item) for item in _instruction_items(program, expander)]
                source = "\n".join([*_flatten(lines), "movz x16, #2", "exit:"])
                code = bytes(ks.asm(source, CODE)[0])
                exit_address = CODE + len(code)
                mu = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                mu.reg_write(UC_ARM64_REG_X27, FRAME_BASE)
                mu.reg_write(UC_ARM64_REG_X26, GUEST)
                mu.reg_write(UC_ARM64_REG_X28, MEMORY_BYTES)
                mu.emu_start(CODE, exit_address)
                actual = (
                    mu.reg_read(UC_ARM64_REG_X16),
                    [int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little") for n in range(SLOTS)],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)


def _flatten(lines):
    for line in lines:
        if isinstance(line, list):
            yield from _flatten(line)
        else:
            yield line


# {"責務": "1つのCoreの展開項目を、ARM64のアセンブリの行にする", "処理": ["ラベル・trap・枠のスロット・メモリ・算術の形に分ける", "64bit定数はmovz/movkで作る(フラグを変えない)"], "引数": ["item: ラベルまたはExpandedInstruction"], "戻り値": ["行、または行のリスト"], "副作用": [], "エラー": ["未対応の命令名はValueError"]}
def _arm64_line(item):
    if isinstance(item, tuple):  # Coreラベル(命令の先頭)
        return f"{_label(item[1])}:"
    opcode, operands = item.opcode, item.operands
    if opcode == "label":  # 展開器が作る局所ラベル
        return f"{_label(operands[0])}:"
    if opcode == "assam_trap":
        return [f"movz x16, #{operands[0]}", "b exit"]
    if opcode == "ldr_slot":
        return f"ldur {operands[0]}, [x27, #{operands[1].offset}]"
    if opcode == "str_slot":
        return f"stur {operands[1]}, [x27, #{operands[0].offset}]"
    if opcode == "mov_imm64":
        value = operands[1] & MASK64
        return [f"movz {operands[0]}, #{value & 0xFFFF}"] + [
            f"movk {operands[0]}, #{(value >> shift) & 0xFFFF}, lsl #{shift}" for shift in (16, 32, 48)
        ]
    if opcode in ("cbz", "cbnz"):
        return f"{opcode} {operands[0]}, {_label(operands[1])}"
    if opcode in ("b", "b.lo"):
        return f"{opcode} {_label(operands[0])}"
    if opcode == "cmp":
        return f"cmp {operands[0]}, {operands[1]}"
    if opcode in ARM_LOADS:
        real, width = ARM_LOADS[opcode]
        return f"{real} {_width(operands[0], width)}, [{operands[1]}, #{operands[2]}]"
    if opcode in ARM_STORES:
        real, width = ARM_STORES[opcode]
        return f"{real} {_width(operands[0], width)}, [{operands[1]}, #{operands[2]}]"
    if opcode in ARM_ALU:
        rendered = [f"#{o}" if isinstance(o, int) else o for o in operands]
        return f"{ARM_ALU[opcode]} " + ", ".join(rendered)
    raise ValueError(f"no ARM64 form for {opcode}")


# 表の命令名 → 実際のARM64の命令名と、値の幅(w: 32bit、x: 64bit)
ARM_LOADS = {"ldrb": ("ldrb", "w"), "ldrsb": ("ldrsb", "x"), "ldrh": ("ldrh", "w"), "ldrsh": ("ldrsh", "x"),
             "ldr_w32": ("ldr", "w"), "ldrsw": ("ldrsw", "x"), "ldr": ("ldr", "x")}
ARM_STORES = {"strb": ("strb", "w"), "strh": ("strh", "w"), "str_w32": ("str", "w"), "str": ("str", "x")}
ARM_ALU = {"add": "add", "and": "and", "eor": "eor", "mul": "mul", "umulh": "umulh", "smulh": "smulh",
           "udiv": "udiv", "sdiv": "sdiv", "lsl": "lsl", "lsr": "lsr"}


def _width(register: str, width: str) -> str:
    return ("w" if width == "w" else "x") + register[1:]


# RISC-V: 組立器を使わず、この検査が使う命令だけを符号化する。Unicornで実行して、表の論理を確かめる
RV_R = {"add": (0x33, 0, 0), "and": (0x33, 7, 0), "xor": (0x33, 4, 0), "sll": (0x33, 1, 0), "srl": (0x33, 5, 0),
        "mul": (0x33, 0, 1), "mulh": (0x33, 1, 1), "mulhu": (0x33, 3, 1), "div": (0x33, 4, 1), "divu": (0x33, 5, 1)}
RV_LOAD = {"lb": 0, "lh": 1, "lw": 2, "ld": 3, "lbu": 4, "lhu": 5, "lwu": 6}
RV_STORE = {"sb": 0, "sh": 1, "sw": 2, "sd": 3}
RV_BRANCH = {"beq": 0, "bne": 1, "bltu": 6}


def _r_type(opc, f3, f7, rd, rs1, rs2):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opc


def _i_type(opc, f3, rd, rs1, imm):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opc


def _s_type(opc, f3, rs1, rs2, imm):
    return (((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | ((imm & 0x1F) << 7) | opc


def _b_type(opc, f3, rs1, rs2, imm):
    return ((((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12)
            | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | opc)


def _j_type(opc, rd, imm):
    return ((((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) | (((imm >> 11) & 1) << 20)
            | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | opc)


def _li_words(rd: int, value: int) -> list[int]:
    """64bit定数を、addi(先頭の11bit)と、11bitずつのslli・oriで作る(固定で11命令)。"""
    chunks = [(value >> (11 * i)) & 0x7FF for i in range(5, -1, -1)]
    words = [_i_type(0x13, 0, rd, 0, chunks[0])]
    for chunk in chunks[1:]:
        words.append(_i_type(0x13, 1, rd, rd, 11))  # slli rd, rd, 11
        words.append(_i_type(0x13, 6, rd, rd, chunk))  # ori rd, rd, chunk
    return words


def _riscv_entries(items):
    """展開項目を、ラベル・命令(符号化の前の形)の列にする。"""
    entries = []
    for item in items:
        if isinstance(item, tuple):
            entries.append(("label", _label(item[1])))
            continue
        opcode, operands = item.opcode, item.operands
        if opcode == "label":
            entries.append(("label", _label(operands[0])))
        elif opcode == "assam_trap":
            entries.append(("li", 5, operands[0]))  # 表の散らし先のスクラッチx5へ種別を入れて終了
            entries.append(("j", "exit"))
        elif opcode == "ld_slot":
            entries.append(("word", _i_type(0x03, 3, _reg_number(operands[0]), 8, operands[1].offset)))
        elif opcode == "sd_slot":
            entries.append(("word", _s_type(0x23, 3, 8, _reg_number(operands[1]), operands[0].offset)))
        elif opcode == "li":
            entries.append(("li", _reg_number(operands[0]), operands[1] & MASK64))
        elif opcode == "addi":
            entries.append(("word", _i_type(0x13, 0, _reg_number(operands[0]), _reg_number(operands[1]), operands[2])))
        elif opcode in RV_R:
            opc, f3, f7 = RV_R[opcode]
            entries.append(("word", _r_type(opc, f3, f7, *map(_reg_number, operands))))
        elif opcode in RV_LOAD:
            entries.append(("word", _i_type(0x03, RV_LOAD[opcode], _reg_number(operands[0]), _reg_number(operands[1]), operands[2])))
        elif opcode in RV_STORE:
            entries.append(("word", _s_type(0x23, RV_STORE[opcode], _reg_number(operands[1]), _reg_number(operands[0]), operands[2])))
        elif opcode in RV_BRANCH:
            entries.append(("branch", RV_BRANCH[opcode], _reg_number(operands[0]), _reg_number(operands[1]), _label(operands[2])))
        elif opcode == "j":
            entries.append(("j", _label(operands[0])))
        else:
            raise ValueError(f"no RISC-V form for {opcode}")
    return entries


def _riscv_words(entries):
    """2パスで番地を決めて符号化する。li・trapの後のjは固定長。"""
    sizes = {"label": 0, "word": 1, "li": 11, "branch": 1, "j": 1}
    address, labels = 0, {}
    for entry in entries:
        if entry[0] == "label":
            labels[entry[1]] = address
        address += 4 * sizes[entry[0]]
    tail = _li_words(5, 2)  # 落ちて終わる: invalid_jump_target(番号2)。trapの飛び先は、この後ろ
    labels["exit"] = address + 4 * len(tail)
    words, pc = [], 0
    for entry in entries:
        kind = entry[0]
        if kind == "label":
            continue
        if kind == "word":
            words.append(entry[1])
        elif kind == "li":
            words.extend(_li_words(entry[1], entry[2]))
        elif kind == "branch":
            words.append(_b_type(0x63, entry[1], entry[2], entry[3], labels[entry[4]] - pc))
        elif kind == "j":
            words.append(_j_type(0x6F, 0, labels[entry[1]] - pc))
        pc = 4 * len(words)
    words.extend(tail)
    return words, labels["exit"]


@unittest.skipUnless(unicorn is not None, "L4 emulator check needs unicorn")
class RiscvEmulatedTest(unittest.TestCase):
    # {"責務": "RISC-V(RV64)の表の展開を符号化してUnicornで実行し、CoreVMの観測と一致することを検査する", "処理": ["Coreプログラムを展開し、符号化する", "Unicornで実行", "trap番号・枠・メモリを比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_run_matches_core_vm(self):
        from unicorn.riscv_const import UC_RISCV_REG_X3, UC_RISCV_REG_X5, UC_RISCV_REG_X8, UC_RISCV_REG_X9
        mapping = TargetMappingLoader().load(ROOT / "examples/targets/riscv64-rv64im-v1.mapping.json")
        expander = MappingExpander(mapping)
        for name, text in PROGRAMS.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = _run_vm(program)
                words, exit_offset = _riscv_words(_riscv_entries(_instruction_items(program, expander)))
                code = b"".join(w.to_bytes(4, "little") for w in words)
                mu = unicorn.Uc(unicorn.UC_ARCH_RISCV, unicorn.UC_MODE_RISCV64)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                mu.reg_write(UC_RISCV_REG_X8, FRAME_BASE)
                mu.reg_write(UC_RISCV_REG_X9, GUEST)
                mu.reg_write(UC_RISCV_REG_X3, MEMORY_BYTES)
                mu.emu_start(CODE, CODE + exit_offset)
                actual = (
                    mu.reg_read(UC_RISCV_REG_X5),
                    [int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little") for n in range(SLOTS)],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
