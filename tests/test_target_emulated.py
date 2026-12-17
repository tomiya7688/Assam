"""枠方式の対応表を、OSSのエミュレータ(Unicorn)で実行してCoreVMと比べる検査(L4、エミュレータ版)。

- ARM64: 対応表の展開を、Keystone(OSSのアセンブラ)で組んで実行する。
- RISC-V: 組立器が無いので、この検査の中で必要な命令だけを符号化する(表の論理を見るための最小限)。
- PowerPC64: Unicornは64bit PowerPCを実行できない(nopでも例外)。命令の一部だけを解釈する
  テスト専用の小さなエミュレータ(ppc64_subset.py)で実行する。

unicornとkeystoneはこの検査だけが使う任意の依存。無い環境ではskipする(リポジトリの実行依存は標準ライブラリのみ)。
メモリ命令は guest 番地を memory_base で割り付けて、範囲外と折返しのtrapも比べる。
"""

import hashlib
import re
import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.core_memory import CoreMemory
from assam.core_vm import CoreVM
from assam.runtime_helpers import call_helper
from assam.translator import MappingExpander, TargetMappingLoader
from assam.translator.entry import entry_moves, halt_result, trap_result
from assam.translator.helper_abi import (
    expand_with_helpers,
    helper_symbol,
)
from assam.translator.trap_ids import TRAP_IDS
from l4_random import random_programs
from l4_programs import (
    GAP_PROGRAMS,
    HELPER_EXPECTED_CALLS,
    HELPER_PROGRAMS,
    HELPER_SET,
    JUMP_PROGRAMS,
    MEMORY_BYTES,
    PROGRAMS,
    SLOTS,
    helper_set_for,
    vm_view,
)
from ppc64_subset import (
    MD_XO,
    XO,
    SubsetCpu,
    SubsetMemory,
    b_word,
    bc_word,
    bcctr_word,
    mtctr_word,
    cmpdi_word,
    cmpl_word,
    d_word,
    ds_word,
    li64,
    md_word,
    x_word,
)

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


def _entry_value(reserved, mapping):
    """予約レジスタに入れる値(表の資源宣言で決まる鍵の値)。"""
    key = next(k for k, v in mapping.resources.abi.items() if v == reserved)
    return {"frame": FRAME_BASE, "memory_base": GUEST, "memory_limit": MEMORY_BYTES}[
        key
    ]


def _enter(mu, mapping, const_module, prefix):
    """入口で、予約レジスタへ値を移す(Unicornのレジスタ定数は表の名前から引く)。"""
    for _, reserved, _ in entry_moves(mapping.target, mapping.resources.abi):
        mu.reg_write(
            getattr(const_module, prefix + reserved.upper()),
            _entry_value(reserved, mapping),
        )


def _exit_value(opcode, operands):
    """trapとhaltの戻り値(入口から返す64bit値)。表の項目から、契約どおりに作る。"""
    if opcode == "assam_halt":
        return halt_result()
    return trap_result(operands[0], operands[1] if len(operands) > 1 else None)


def _mov64(register, value):
    """64bit定数をレジスタへ入れる(movz・movk。フラグは変えない)。"""
    lines = [f"movz {register}, #{value & 0xFFFF}"]
    lines += [
        f"movk {register}, #{(value >> shift) & 0xFFFF}, lsl #{shift}"
        for shift in (16, 32, 48)
    ]
    return lines


def _label(name: str) -> str:
    # 局所ラベルはL<n>.を_に、Coreラベルはc_接頭辞にする(asの名前として安全にする)
    if re.match(r"L\d+\.", name):
        return name.replace(".", "_")
    return "c_" + name


def _reg_number(name: str) -> int:
    return int(name[1:])


def _run_vm(program):
    return vm_view(
        CoreVM(program, memory_bytes=MEMORY_BYTES, segments=[], max_steps=10_000).run()
    )


# {"責務": "MappingExpander(helpers=...).expandの結果を、命令ごとの局所ラベル pc<n> 付きの項目の列にする(登録helperの集合を入力として使う経路)", "処理": ["Coreラベルと pc<n> を命令indexごとに置く", "expandの結果を source_index で命令ごとに束ねて続ける", "末尾のCoreラベルを置く"], "引数": ["program: Core Program", "mapping: 対応表", "helpers: 登録済みhelper番号の集合"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _expanded_labelled_items(program, mapping, helpers):
    positions: dict[int, list[str]] = {}
    for name, position in program.labels.items():
        positions.setdefault(position, []).append(name)
    grouped: dict[int, list] = {}
    for item in MappingExpander(mapping, helpers=helpers).expand(program):
        grouped.setdefault(item.source_index, []).append(item)
    items = []
    for index in range(len(program.instructions)):
        items.extend(("label", name) for name in positions.get(index, []))
        items.append(("label", f"pc{index}"))
        items.extend(grouped.get(index, []))
    items.extend(
        ("label", name) for name in positions.get(len(program.instructions), [])
    )
    return items


# {"責務": "ARM64用に、命令の先頭へ局所ラベル pc<n> を置いた項目の列を作る(飛び石表の飛び先、PRO-39)", "処理": ["Coreラベルを置く", "命令ごとに pc<n> を置いて展開する"], "引数": ["program: Core Program", "expander: 展開器", "helpers: 登録済みhelper番号の集合(既定は空=通常の展開)"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _index_labelled_items(program, expander, helpers=frozenset()):
    positions: dict[int, list[str]] = {}
    for name, position in program.labels.items():
        positions.setdefault(position, []).append(name)
    items = []
    for index, instruction in enumerate(program.instructions):
        items.extend(("label", name) for name in positions.get(index, []))
        items.append(("label", f"pc{index}"))
        items.extend(
            expand_with_helpers(
                expander, instruction, index, len(program.instructions), helpers
            )
        )
    items.extend(
        ("label", name) for name in positions.get(len(program.instructions), [])
    )
    return items


# {"責務": "index_jumpをARM64の命令列にする(範囲検査・飛び石表への間接分岐)", "処理": ["範囲外ならinvalid_jump_targetの値をx0へ入れてtrap helperへ", "飛び石の番地をtempに置き、indexを4倍して足し、br する"], "引数": ["reg: 飛び先のindexを持つレジスタ", "temp: 一時に使う別のレジスタ", "count: Coreの命令数", "site: 局所ラベルを一意にする番号"], "戻り値": ["asの行の列"], "副作用": [], "エラー": []}
def _arm_index_jump_lines(reg, temp, count, site):
    ok = f"ok{site}"
    return [
        f"cmp {reg}, #{count}",
        f"b.lo {ok}",
        *_mov64("x0", trap_result(TRAP_IDS["invalid_jump_target"], None)),
        "b trap_helper",
        f"{ok}:",
        f"adr {temp}, jump_stubs",
        f"lsl {reg}, {reg}, #2",
        f"add {reg}, {reg}, {temp}",
        f"br {reg}",
    ]


# {"責務": "飛び石表を作る。各Core命令は固定長4byteの b で、その命令の先頭へ飛ぶ", "処理": ["jump_stubsを置く", "命令ごとに b c_pc<k> を置く"], "引数": ["count: Coreの命令数"], "戻り値": ["asの行の列"], "副作用": [], "エラー": []}
def _arm_stub_lines(count):
    return ["jump_stubs:"] + [f"b c_pc{k}" for k in range(count)]


# helper呼出しで、結果以外の呼出し側保存でないレジスタに入れる目印(組立ての誤りを隠さないため)
POISON = 0xBAD0BAD0BAD00000


# {"責務": "stubの番地でhelperの結果を計算し、結果以外の呼出し側保存でないレジスタを目印で壊す(Unicornのcodeフック)", "処理": ["引数レジスタ(r1〜r6に当たる6つ)を読む", "guestメモリをCoreMemoryへ写し、参照実装(runtime_helpers.call_helper)で計算する", "メモリを書き戻す", "結果を結果レジスタへ書く", "他の呼出し側保存でないレジスタに目印を書く", "stub別に呼出し回数を数える"], "フィールド": ["mu: Unicorn", "addresses: stubの番地→helper番号", "arguments: 引数レジスタのUnicorn定数の列", "results: 結果レジスタの定数の列(r1用、r2用)", "poisoned: 壊すレジスタの定数の列", "calls: helper番号→呼出し回数"], "副作用": ["guestメモリとレジスタを書く"], "エラー": []}
class HelperStubs:
    def __init__(self, mu, addresses, arguments, results, poisoned):
        self.mu = mu
        self.addresses = addresses
        self.arguments = arguments
        self.results = results
        self.poisoned = poisoned
        self.calls = {number: 0 for number in addresses.values()}
        mu.hook_add(
            unicorn.UC_HOOK_CODE,
            self._on_code,
            begin=min(addresses),
            end=max(addresses),
        )

    # {"責務": "命令の実行前に呼ばれ、stubの先頭ならhelperを実行する", "処理": ["stubの番地か確かめる", "参照実装で計算して結果を書く", "目印でレジスタを壊す"], "引数": ["uc: Unicorn", "address: 命令の番地", "size: 命令の長さ", "user_data: 未使用"], "戻り値": [], "副作用": ["メモリとレジスタを書く"], "エラー": []}
    def _on_code(self, uc, address, size, user_data):
        number = self.addresses.get(address)
        if number is None:
            return
        self.calls[number] += 1
        args = [uc.reg_read(register) for register in self.arguments]
        memory = CoreMemory(MEMORY_BYTES)
        memory.data[:] = bytes(uc.mem_read(GUEST, MEMORY_BYTES))
        r1, r2 = call_helper(number, args, memory)
        uc.mem_write(GUEST, bytes(memory.data))
        for index, register in enumerate(self.poisoned):
            uc.reg_write(register, POISON + index)
        uc.reg_write(self.results[0], r1)
        uc.reg_write(self.results[1], r2)


# {"責務": "helperを含む実行の後で、helperの呼出し回数と予約レジスタの不変を確かめる", "処理": ["呼出し回数の合計がHELPER_EXPECTED_CALLSと一致するか", "実行前に控えた予約レジスタの値が変わっていないか"], "引数": ["test: TestCase", "name: プログラム名", "stubs: HelperStubs", "mu: Unicorn", "before: 実行前の{レジスタ定数: 値}"], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
def _assert_helper_run(test, name, stubs, mu, before):
    test.assertEqual(sum(stubs.calls.values()), HELPER_EXPECTED_CALLS[name])
    after = {register: mu.reg_read(register) for register in before}
    test.assertEqual(after, before)


@unittest.skipUnless(
    unicorn is not None and keystone is not None,
    "L4 emulator check needs unicorn and keystone",
)
class Arm64EmulatedTest(unittest.TestCase):
    # {"責務": "ARM64の表の展開を組んでUnicornで実行し、CoreVMの観測と一致することを検査する", "処理": ["Coreプログラムを展開し、ARM64の命令列にする", "Keystoneで組む", "Unicornで実行", "trap番号・レジスタ・メモリのsha256を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_run_matches_core_vm(self):
        from unicorn.arm64_const import UC_ARM64_REG_X0

        mapping = TargetMappingLoader().load(
            ROOT / "examples/targets/aarch64-a64-v1.mapping.json"
        )
        expander = MappingExpander(mapping)
        ks = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)
        for name, text in {
            **PROGRAMS,
            **JUMP_PROGRAMS,
            **GAP_PROGRAMS,
            **random_programs(),
        }.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = _run_vm(program)
                lines = []
                for item in _index_labelled_items(program, expander):
                    if isinstance(item, tuple) or item.opcode != "assam_index_jump":
                        lines.append(_arm64_line(item))
                        continue
                    reg = item.operands[0]
                    temp = next(r for r in mapping.resources.scratch if r != reg)
                    lines.append(
                        _arm_index_jump_lines(
                            reg, temp, len(program.instructions), len(lines)
                        )
                    )
                # 末尾は b exit で飛び石表を飛び越える(表は落ちて入らない)
                source = "\n".join(
                    [
                        *_flatten(lines),
                        "movz x0, #2",
                        "trap_helper:",
                        "b exit",
                        *_arm_stub_lines(len(program.instructions)),
                        "exit:",
                    ]
                )
                code = bytes(ks.asm(source, CODE)[0])
                exit_address = CODE + len(code)
                mu = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                _enter(mu, mapping, unicorn.arm64_const, "UC_ARM64_REG_")
                mu.emu_start(CODE, exit_address)
                actual = (
                    mu.reg_read(UC_ARM64_REG_X0),
                    [
                        int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little")
                        for n in range(SLOTS)
                    ],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)

    # {"責務": "登録済みhelperの呼出し(bl assam_helper_<N>)を含むプログラムをARM64で実行し、CoreVM(helper集合つき)と一致することを検査する", "処理": ["helperごとに ret だけのstubを置く", "stubの番地のcodeフックでhelperを計算し、結果以外の呼出し側保存でないレジスタを壊す", "観測の一致、呼出し回数、予約レジスタとspの不変を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_helper_run_matches_core_vm(self):
        from unicorn import arm64_const as c

        mapping = TargetMappingLoader().load(
            ROOT / "examples/targets/aarch64-a64-v1.mapping.json"
        )
        expander = MappingExpander(mapping)
        # 設計§8の呼出し規約を、実装の表とは別に書く(同じ表を使うと取り違えを見逃す)
        arguments, results = [f"x{n}" for n in range(6)], ["x0", "x1"]
        ks = keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN)
        numbers = sorted(HELPER_SET)
        # 結果以外の呼出し側保存でないレジスタ(x0〜x17。x18は予約)
        poisoned = [
            getattr(c, f"UC_ARM64_REG_X{n}") for n in range(0, 18) if n not in (0, 1)
        ]
        # 予約レジスタ(x30はblが書くので除く)とsp
        reserved = [r for r in mapping.resources.reserved if r != "x30"]
        for name, text in HELPER_PROGRAMS.items():
            with self.subTest(program=name):
                helpers = helper_set_for(name)
                program = CoreParser().parse(text)
                expected = vm_view(
                    CoreVM(
                        program,
                        memory_bytes=MEMORY_BYTES,
                        segments=[],
                        max_steps=10_000,
                        helpers=helpers,
                    ).run()
                )
                lines = []
                for item in _index_labelled_items(program, expander, helpers):
                    lines.append(_arm64_line(item))
                stub_lines = []
                for number in numbers:
                    stub_lines += [f"{helper_symbol(number)}:", "ret"]
                source = "\n".join(
                    [
                        *_flatten(lines),
                        "movz x0, #2",
                        "trap_helper:",
                        "b exit",
                        *_arm_stub_lines(len(program.instructions)),
                        *stub_lines,
                        "exit:",
                    ]
                )
                code = bytes(ks.asm(source, CODE)[0])
                exit_address = CODE + len(code)
                addresses = {
                    exit_address - 4 * (len(numbers) - k): number
                    for k, number in enumerate(numbers)
                }
                mu = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                _enter(mu, mapping, unicorn.arm64_const, "UC_ARM64_REG_")
                # 目印を入れる予約レジスタ(入口が決めないもの)とsp
                for sentinel, register in enumerate(["x18", "x29"]):
                    mu.reg_write(
                        getattr(c, f"UC_ARM64_REG_{register.upper()}"),
                        0x5E5E000000 + sentinel,
                    )
                mu.reg_write(c.UC_ARM64_REG_SP, FRAME + 0x800)
                before_registers = [c.UC_ARM64_REG_SP] + [
                    getattr(c, f"UC_ARM64_REG_{r.upper()}") for r in reserved
                ]
                before = {r: mu.reg_read(r) for r in before_registers}
                stubs = HelperStubs(
                    mu,
                    addresses,
                    [getattr(c, f"UC_ARM64_REG_{r.upper()}") for r in arguments],
                    [getattr(c, f"UC_ARM64_REG_{r.upper()}") for r in results],
                    poisoned,
                )
                mu.emu_start(CODE, exit_address)
                actual = (
                    mu.reg_read(c.UC_ARM64_REG_X0),
                    [
                        int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little")
                        for n in range(SLOTS)
                    ],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)
                _assert_helper_run(self, name, stubs, mu, before)


def _flatten(lines):
    for line in lines:
        if isinstance(line, list):
            yield from _flatten(line)
        else:
            yield line


# {"責務": "1つのCoreの展開項目を、ARM64のアセンブリの行にする", "処理": ["ラベル・trap・helper呼出し・枠のスロット・メモリ・算術の形に分ける", "64bit定数はmovz/movkで作る(フラグを変えない)"], "引数": ["item: ラベルまたはExpandedInstruction"], "戻り値": ["行、または行のリスト"], "副作用": [], "エラー": ["未対応の命令名はValueError"]}
def _arm64_line(item):
    if isinstance(item, tuple):  # Coreラベル(命令の先頭)
        return f"{_label(item[1])}:"
    opcode, operands = item.opcode, item.operands
    if opcode == "label":  # 展開器が作る局所ラベル
        return f"{_label(operands[0])}:"
    if opcode in ("assam_trap", "assam_halt"):  # 第1引数に戻り値を入れてtrap helperへ
        return [*_mov64("x0", _exit_value(opcode, operands)), "b trap_helper"]
    if opcode == "assam_helper":  # 登録済みhelperの呼出し。stubが戻る
        return f"bl {helper_symbol(operands[0])}"
    if opcode == "ldr_slot":
        return f"ldur {operands[0]}, [x27, #{operands[1].offset}]"
    if opcode == "str_slot":
        return f"stur {operands[1]}, [x27, #{operands[0].offset}]"
    if opcode == "mov_imm64":
        value = operands[1] & MASK64
        return [f"movz {operands[0]}, #{value & 0xFFFF}"] + [
            f"movk {operands[0]}, #{(value >> shift) & 0xFFFF}, lsl #{shift}"
            for shift in (16, 32, 48)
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
ARM_LOADS = {
    "ldrb": ("ldrb", "w"),
    "ldrsb": ("ldrsb", "x"),
    "ldrh": ("ldrh", "w"),
    "ldrsh": ("ldrsh", "x"),
    "ldr_w32": ("ldr", "w"),
    "ldrsw": ("ldrsw", "x"),
    "ldr": ("ldr", "x"),
}
ARM_STORES = {
    "strb": ("strb", "w"),
    "strh": ("strh", "w"),
    "str_w32": ("str", "w"),
    "str": ("str", "x"),
}
ARM_ALU = {
    "add": "add",
    "and": "and",
    "eor": "eor",
    "mul": "mul",
    "umulh": "umulh",
    "smulh": "smulh",
    "udiv": "udiv",
    "sdiv": "sdiv",
    "lsl": "lsl",
    "lsr": "lsr",
}


def _width(register: str, width: str) -> str:
    return ("w" if width == "w" else "x") + register[1:]


# RISC-V: 組立器を使わず、この検査が使う命令だけを符号化する。Unicornで実行して、表の論理を確かめる
RV_R = {
    "add": (0x33, 0, 0),
    "and": (0x33, 7, 0),
    "xor": (0x33, 4, 0),
    "sll": (0x33, 1, 0),
    "srl": (0x33, 5, 0),
    "mul": (0x33, 0, 1),
    "mulh": (0x33, 1, 1),
    "mulhu": (0x33, 3, 1),
    "div": (0x33, 4, 1),
    "divu": (0x33, 5, 1),
}
RV_LOAD = {"lb": 0, "lh": 1, "lw": 2, "ld": 3, "lbu": 4, "lhu": 5, "lwu": 6}
RV_STORE = {"sb": 0, "sh": 1, "sw": 2, "sd": 3}
RV_BRANCH = {"beq": 0, "bne": 1, "bltu": 6}


def _r_type(opc, f3, f7, rd, rs1, rs2):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opc


def _i_type(opc, f3, rd, rs1, imm):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | opc


def _s_type(opc, f3, rs1, rs2, imm):
    return (
        (((imm >> 5) & 0x7F) << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (f3 << 12)
        | ((imm & 0x1F) << 7)
        | opc
    )


def _b_type(opc, f3, rs1, rs2, imm):
    return (
        (((imm >> 12) & 1) << 31)
        | (((imm >> 5) & 0x3F) << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (f3 << 12)
        | (((imm >> 1) & 0xF) << 8)
        | (((imm >> 11) & 1) << 7)
        | opc
    )


def _j_type(opc, rd, imm):
    return (
        (((imm >> 20) & 1) << 31)
        | (((imm >> 1) & 0x3FF) << 21)
        | (((imm >> 11) & 1) << 20)
        | (((imm >> 12) & 0xFF) << 12)
        | (rd << 7)
        | opc
    )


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
        elif opcode in (
            "assam_trap",
            "assam_halt",
        ):  # 第1引数(a0)に戻り値を入れてtrap helperへ
            entries.append(("li", 10, _exit_value(opcode, operands)))
            entries.append(("j", "trap_helper"))
        elif opcode == "assam_helper":  # 登録済みhelperの呼出し(jal ra)。stubが戻る
            entries.append(("jal", helper_symbol(operands[0])))
        elif opcode == "ld_slot":
            entries.append(
                (
                    "word",
                    _i_type(0x03, 3, _reg_number(operands[0]), 8, operands[1].offset),
                )
            )
        elif opcode == "sd_slot":
            entries.append(
                (
                    "word",
                    _s_type(0x23, 3, 8, _reg_number(operands[1]), operands[0].offset),
                )
            )
        elif opcode == "li":
            entries.append(("li", _reg_number(operands[0]), operands[1] & MASK64))
        elif opcode == "addi":
            entries.append(
                (
                    "word",
                    _i_type(
                        0x13,
                        0,
                        _reg_number(operands[0]),
                        _reg_number(operands[1]),
                        operands[2],
                    ),
                )
            )
        elif opcode in RV_R:
            opc, f3, f7 = RV_R[opcode]
            entries.append(("word", _r_type(opc, f3, f7, *map(_reg_number, operands))))
        elif opcode in RV_LOAD:
            entries.append(
                (
                    "word",
                    _i_type(
                        0x03,
                        RV_LOAD[opcode],
                        _reg_number(operands[0]),
                        _reg_number(operands[1]),
                        operands[2],
                    ),
                )
            )
        elif opcode in RV_STORE:
            entries.append(
                (
                    "word",
                    _s_type(
                        0x23,
                        RV_STORE[opcode],
                        _reg_number(operands[1]),
                        _reg_number(operands[0]),
                        operands[2],
                    ),
                )
            )
        elif opcode in RV_BRANCH:
            entries.append(
                (
                    "branch",
                    RV_BRANCH[opcode],
                    _reg_number(operands[0]),
                    _reg_number(operands[1]),
                    _label(operands[2]),
                )
            )
        elif opcode == "j":
            entries.append(("j", _label(operands[0])))
        else:
            raise ValueError(f"no RISC-V form for {opcode}")
    return entries


# {"責務": "index_jumpをRISC-V(RV64)の項目にする(範囲検査・飛び石表へのjalr、PRO-39)", "処理": ["範囲外ならinvalid_jump_targetの値をa0へ入れてtrap helperへ", "飛び石の番地をtempに置き、indexを4倍して足し、jalr x0で飛ぶ"], "引数": ["reg: 飛び先のindexを持つ番号", "temp: 一時に使う別の番号", "count: Coreの命令数", "site: 局所ラベルを一意にする番号"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _riscv_index_jump_entries(reg, temp, count, site):
    ok = f"ok{site}"
    return [
        ("li", temp, count),
        ("branch", RV_BRANCH["bltu"], reg, temp, ok),
        ("li", 10, trap_result(TRAP_IDS["invalid_jump_target"], None)),
        ("j", "trap_helper"),
        ("label", ok),
        ("pcrel", temp, "jump_stubs"),
        ("word", _i_type(0x13, 1, reg, reg, 2)),  # slli reg, reg, 2
        ("word", _r_type(*RV_R["add"], reg, reg, temp)),
        ("word", _i_type(0x67, 0, 0, reg, 0)),  # jalr x0, 0(reg)
    ]


# {"責務": "RISC-V(RV64)の項目を、program全体の命令列にする(飛び石表と落ちて終わる部分を含む)", "処理": ["index_jumpは下ろしてから、他は命令ごとに符号化の前の形にする", "末尾に落ちて終わる部分と飛び石表を付ける"], "引数": ["items: 展開項目の列(pc<n>ラベル付き)", "mapping: 表", "count: Coreの命令数", "stub_numbers: helperのstubを置くhelper番号の列(既定は空)"], "戻り値": ["符号化の前の項目の列"], "副作用": [], "エラー": []}
def _riscv_program_entries(items, mapping, count, stub_numbers=()):
    entries = []
    for item in items:
        if not isinstance(item, tuple) and item.opcode == "assam_index_jump":
            reg = item.operands[0]
            temp = next(r for r in mapping.resources.scratch if r != reg)
            entries += _riscv_index_jump_entries(
                _reg_number(reg), _reg_number(temp), count, len(entries)
            )
        else:
            entries += _riscv_entries([item])
    return entries + _riscv_tail(count, stub_numbers)


# {"責務": "RISC-V: 落ちて終わる部分と飛び石表を作る。通常の経路は飛び石表を飛び越える", "処理": ["invalid_jump_targetを置いてexitへ飛ぶ", "飛び石表は命令ごとの j", "trap helperとexitは同じ番地"], "引数": ["count: Coreの命令数", "stub_numbers: helperのstub(ret相当のjalr x0, ra)を置くhelper番号の列"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _riscv_tail(count, stub_numbers=()):
    stubs = []
    for (
        number
    ) in stub_numbers:  # 通常の経路はj exitで飛び越える。jalr x0, 0(ra)で呼出し元へ戻る
        stubs += [
            ("label", helper_symbol(number)),
            ("word", _i_type(0x67, 0, 0, 1, 0)),
        ]
    return [
        ("li", 10, trap_result(TRAP_IDS["invalid_jump_target"], None)),
        ("j", "exit"),
        *stubs,
        ("label", "jump_stubs"),
        *[("j", f"c_pc{k}") for k in range(count)],
        ("label", "trap_helper"),
        ("label", "exit"),
    ]


def _riscv_words(entries):
    """2パスで番地を決めて符号化する。li・trapの後のjは固定長。"""
    words, labels = _riscv_layout(entries)
    return words, labels["exit"]


def _riscv_layout(entries):
    """2パスで番地を決めて符号化し、(語の列, ラベル名→先頭からのバイト数)を返す。"""
    sizes = {"label": 0, "word": 1, "li": 11, "branch": 1, "j": 1, "jal": 1, "pcrel": 2}
    address, labels = 0, {}
    for entry in entries:
        if entry[0] == "label":
            labels[entry[1]] = address
        address += 4 * sizes[entry[0]]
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
            words.append(
                _b_type(0x63, entry[1], entry[2], entry[3], labels[entry[4]] - pc)
            )
        elif kind == "j":
            words.append(_j_type(0x6F, 0, labels[entry[1]] - pc))
        elif kind == "jal":  # jal ra, 対象(戻り先はra)
            words.append(_j_type(0x6F, 1, labels[entry[1]] - pc))
        elif kind == "pcrel":  # auipc rd, hi ; addi rd, rd, lo(pcからの差)
            offset = labels[entry[2]] - pc
            hi = (offset + 0x800) >> 12
            lo = offset - (hi << 12)
            words.append(((hi << 12) & 0xFFFFFFFF) | (entry[1] << 7) | 0x17)
            words.append(_i_type(0x13, 0, entry[1], entry[1], lo))
        pc = 4 * len(words)
    return words, labels


@unittest.skipUnless(unicorn is not None, "L4 emulator check needs unicorn")
class RiscvEmulatedTest(unittest.TestCase):
    # {"責務": "RISC-V(RV64)の表の展開を符号化してUnicornで実行し、CoreVMの観測と一致することを検査する", "処理": ["Coreプログラムを展開し、符号化する", "Unicornで実行", "trap番号・枠・メモリを比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_run_matches_core_vm(self):
        from unicorn.riscv_const import UC_RISCV_REG_X10

        mapping = TargetMappingLoader().load(
            ROOT / "examples/targets/riscv64-rv64im-v1.mapping.json"
        )
        expander = MappingExpander(mapping)
        for name, text in {
            **PROGRAMS,
            **JUMP_PROGRAMS,
            **GAP_PROGRAMS,
            **random_programs(),
        }.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = _run_vm(program)
                words, exit_offset = _riscv_words(
                    _riscv_program_entries(
                        _index_labelled_items(program, expander),
                        mapping,
                        len(program.instructions),
                    )
                )
                code = b"".join(w.to_bytes(4, "little") for w in words)
                mu = unicorn.Uc(unicorn.UC_ARCH_RISCV, unicorn.UC_MODE_RISCV64)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                _enter(mu, mapping, unicorn.riscv_const, "UC_RISCV_REG_")
                mu.emu_start(CODE, CODE + exit_offset)
                actual = (
                    mu.reg_read(UC_RISCV_REG_X10),
                    [
                        int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little")
                        for n in range(SLOTS)
                    ],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)

    # {"責務": "登録済みhelperの呼出し(jal ra, assam_helper_<N>)を含むプログラムをRISC-Vで実行し、CoreVM(helper集合つき)と一致することを検査する", "処理": ["helperごとに jalr x0, 0(ra) だけのstubを置く", "stubの番地のcodeフックでhelperを計算し、結果以外の呼出し側保存でないレジスタ(a2〜a7・t0〜t6)を壊す", "観測の一致、呼出し回数、予約レジスタの不変を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_emulated_helper_run_matches_core_vm(self):
        from unicorn import riscv_const as c

        mapping = TargetMappingLoader().load(
            ROOT / "examples/targets/riscv64-rv64im-v1.mapping.json"
        )
        # 設計§8の呼出し規約(a0〜a5・a0/a1)を、実装の表とは別に書く
        arguments, results = [f"x{n}" for n in range(10, 16)], ["x10", "x11"]
        numbers = sorted(HELPER_SET)
        # a2〜a7(x12〜x17)とt0〜t6(x5〜x7・x28〜x31)。a0・a1は結果
        poisoned = [
            getattr(c, f"UC_RISCV_REG_X{n}")
            for n in (12, 13, 14, 15, 16, 17, 5, 6, 7, 28, 29, 30, 31)
        ]
        for name, text in HELPER_PROGRAMS.items():
            with self.subTest(program=name):
                helpers = helper_set_for(name)
                program = CoreParser().parse(text)
                expected = vm_view(
                    CoreVM(
                        program,
                        memory_bytes=MEMORY_BYTES,
                        segments=[],
                        max_steps=10_000,
                        helpers=helpers,
                    ).run()
                )
                words, labels = _riscv_layout(
                    _riscv_program_entries(
                        _expanded_labelled_items(program, mapping, helpers),
                        mapping,
                        len(program.instructions),
                        numbers,
                    )
                )
                code = b"".join(w.to_bytes(4, "little") for w in words)
                mu = unicorn.Uc(unicorn.UC_ARCH_RISCV, unicorn.UC_MODE_RISCV64)
                mu.mem_map(CODE, 0x1000)
                mu.mem_map(FRAME, 0x1000)
                mu.mem_map(GUEST, 0x1000)
                mu.mem_write(CODE, code)
                _enter(mu, mapping, unicorn.riscv_const, "UC_RISCV_REG_")
                # 入口が決めない予約レジスタ(sp・tp)に目印を入れ、予約レジスタ全部の不変を確かめる
                for sentinel, register in enumerate(["x2", "x4"]):
                    mu.reg_write(
                        getattr(c, f"UC_RISCV_REG_{register.upper()}"),
                        0x5E5E000000 + sentinel,
                    )
                before = {
                    getattr(c, f"UC_RISCV_REG_{r.upper()}"): mu.reg_read(
                        getattr(c, f"UC_RISCV_REG_{r.upper()}")
                    )
                    for r in mapping.resources.reserved
                }
                stubs = HelperStubs(
                    mu,
                    {CODE + labels[helper_symbol(n)]: n for n in numbers},
                    [getattr(c, f"UC_RISCV_REG_{r.upper()}") for r in arguments],
                    [getattr(c, f"UC_RISCV_REG_{r.upper()}") for r in results],
                    poisoned,
                )
                mu.emu_start(CODE, CODE + labels["exit"])
                actual = (
                    mu.reg_read(c.UC_RISCV_REG_X10),
                    [
                        int.from_bytes(mu.mem_read(FRAME_BASE + 8 * n, 8), "little")
                        for n in range(SLOTS)
                    ],
                    hashlib.sha256(bytes(mu.mem_read(GUEST, MEMORY_BYTES))).hexdigest(),
                )
                self.assertEqual(actual, expected)
                _assert_helper_run(self, name, stubs, mu, before)


# PowerPC64: 表の命令を符号化し、ppc64_subset.pyの小さなエミュレータで実行する(ビッグエンディアン)
PPC_ALU_X = {
    "add": XO["add"],
    "mulld": XO["mulld"],
    "mulhd": XO["mulhd"],
    "mulhdu": XO["mulhdu"],
    "divd": XO["divd"],
    "divdu": XO["divdu"],
}
PPC_LOGIC_X = {"and": XO["and"], "xor": XO["xor"], "sld": XO["sld"], "srd": XO["srd"]}
PPC_DISP_LOADS = {"lbz": 34, "lhz": 40, "lha": 42, "lwz": 32}
PPC_DISP_STORES = {"stb": 38, "sth": 44, "stw": 36}
PPC_BRX = {"ldbrx", "lwbrx", "lhbrx", "stdbrx", "stwbrx", "sthbrx"}
PPC_FRAME = 30  # 枠の基底(表のABI frame)
PPC_BC = {"beq": (12, 2), "bne": (4, 2), "blt": (12, 0)}  # (BO, BI)。cr0


# {"責務": "展開項目を、ラベル・trap・命令・分岐の列にする", "処理": ["Core・局所ラベルは名前を変える", "枠の読み書きはr30を基底にする", "反転命令はRA欄を値0にする"], "引数": ["items: 展開項目の列"], "戻り値": ["(種類, 中身)の列"], "副作用": [], "エラー": ["未対応の命令名はValueError"]}
def _ppc_entries(items):
    """展開項目を、ラベル・trap・命令・分岐の列にする。番地は後で決める。"""
    entries = []
    for item in items:
        if isinstance(item, tuple):  # Coreラベル(命令の先頭)
            entries.append(("label", _label(item[1])))
            continue
        opcode, ops = item.opcode, item.operands
        if opcode == "label":
            entries.append(("label", _label(ops[0])))
        elif opcode in (
            "assam_trap",
            "assam_halt",
        ):  # 第1引数(r3)に戻り値を入れてtrap helperへ
            entries.append(("trapval", _exit_value(opcode, ops)))
        elif opcode == "li":
            entries.append(("li", _reg_number(ops[0]), ops[1] & MASK64))
        elif opcode == "ld_slot":
            entries.append(
                ("word", ds_word(58, _reg_number(ops[0]), PPC_FRAME, ops[1].offset, 0))
            )
        elif opcode == "std_slot":
            entries.append(
                ("word", ds_word(62, _reg_number(ops[1]), PPC_FRAME, ops[0].offset, 0))
            )
        elif opcode == "addi":
            entries.append(
                ("word", d_word(14, _reg_number(ops[0]), _ppc_reg(ops[1]), ops[2]))
            )
        elif opcode == "cmpdi":
            entries.append(("word", cmpdi_word(_reg_number(ops[1]), ops[2])))
        elif opcode == "cmpld":
            entries.append(
                ("word", cmpl_word(_reg_number(ops[1]), _reg_number(ops[2])))
            )
        elif opcode in PPC_BC:
            bo, bi = PPC_BC[opcode]
            entries.append(("bc", bo, bi, _label(ops[1])))
        elif opcode == "b":
            entries.append(("b", _label(ops[0])))
        elif opcode == "neg":
            entries.append(
                ("word", x_word(_reg_number(ops[0]), _reg_number(ops[1]), 0, XO["neg"]))
            )
        elif opcode in PPC_ALU_X:
            entries.append(
                (
                    "word",
                    x_word(
                        _reg_number(ops[0]),
                        _reg_number(ops[1]),
                        _reg_number(ops[2]),
                        PPC_ALU_X[opcode],
                    ),
                )
            )
        elif (
            opcode in PPC_LOGIC_X
        ):  # 論理・シフト: RA(表の先頭) ← RS(2番目) op RB(3番目)
            entries.append(
                (
                    "word",
                    x_word(
                        _reg_number(ops[1]),
                        _reg_number(ops[0]),
                        _reg_number(ops[2]),
                        PPC_LOGIC_X[opcode],
                    ),
                )
            )
        elif opcode in ("extsb", "extsh", "extsw"):  # RA ← 符号拡張したRS
            xo = {"extsb": XO["extsb"], "extsh": XO["extsh"], "extsw": XO["extsw"]}[
                opcode
            ]
            entries.append(
                ("word", x_word(_reg_number(ops[1]), _reg_number(ops[0]), 0, xo))
            )
        elif opcode == "rldicl":
            entries.append(
                (
                    "word",
                    md_word(
                        0, _reg_number(ops[1]), _reg_number(ops[0]), ops[2], ops[3]
                    ),
                )
            )
        elif opcode in PPC_BRX:  # 反転命令: RA欄は値0(リテラル)、RB欄がEA
            reg, base, index = (
                _reg_number(ops[0]),
                _ppc_reg(ops[1]),
                _reg_number(ops[2]),
            )
            xo = XO[opcode]
            entries.append(("word", x_word(reg, base, index, xo)))
        elif opcode in ("ld", "lwa"):
            xo2 = 0 if opcode == "ld" else 2
            entries.append(
                (
                    "word",
                    ds_word(58, _reg_number(ops[0]), _reg_number(ops[1]), ops[2], xo2),
                )
            )
        elif opcode == "std":
            entries.append(
                (
                    "word",
                    ds_word(62, _reg_number(ops[0]), _reg_number(ops[1]), ops[2], 0),
                )
            )
        elif opcode in PPC_DISP_LOADS:
            entries.append(
                (
                    "word",
                    d_word(
                        PPC_DISP_LOADS[opcode],
                        _reg_number(ops[0]),
                        _reg_number(ops[1]),
                        ops[2],
                    ),
                )
            )
        elif opcode in PPC_DISP_STORES:
            entries.append(
                (
                    "word",
                    d_word(
                        PPC_DISP_STORES[opcode],
                        _reg_number(ops[0]),
                        _reg_number(ops[1]),
                        ops[2],
                    ),
                )
            )
        else:
            raise ValueError(f"no PowerPC64 form for {opcode}")
    return entries


# {"責務": "レジスタ名を番号にし、値0(リテラル)はそのまま返す", "処理": [], "引数": ["operand: レジスタ名または整数"], "戻り値": ["番号または整数"], "副作用": [], "エラー": []}
def _ppc_reg(operand):
    """レジスタ名は番号に、0は値0(リテラル)のまま返す。"""
    return operand if isinstance(operand, int) else _reg_number(operand)


# {"責務": "2パスで番地を決め、ビッグエンディアンの命令語を作る", "処理": ["trapとliの大きさを固定して番地を計算する", "終了の番地は、落ちて終わる命令(r11=2)の後ろ"], "引数": ["entries: _ppc_entriesの結果"], "戻り値": ["(命令語の列, 終了の番地(先頭からの相対))"], "副作用": [], "エラー": []}
# {"責務": "index_jumpをPowerPC64(ビッグエンディアン)の項目にする(範囲検査・飛び石表へのbctr、PRO-39)", "処理": ["範囲外ならinvalid_jump_targetの値をr3へ入れてtrap helperへ", "飛び石の絶対番地をtempに置き、indexを4倍して足し、mtctr・bctrで飛ぶ"], "引数": ["reg: 飛び先のindexを持つ番号", "temp: 一時に使う別の番号", "count: Coreの命令数", "site: 局所ラベルを一意にする番号"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _ppc_index_jump_entries(reg, temp, count, site):
    ok = f"ok{site}"
    return [
        ("li", temp, count),
        ("word", cmpl_word(reg, temp)),  # 符号なしの比較。reg < count なら分岐
        ("bc", 12, 0, ok),
        ("trapval", trap_result(TRAP_IDS["invalid_jump_target"], None)),
        ("label", ok),
        ("addr", temp, "jump_stubs"),
        ("word", md_word(MD_XO["rldicr"], reg, reg, 2, 61)),  # sldi reg, reg, 2
        ("word", x_word(reg, reg, temp, XO["add"])),
        ("word", mtctr_word(reg)),
        ("word", bcctr_word()),
    ]


# {"責務": "PowerPC64: 落ちて終わる部分と飛び石表を作る。通常の経路は飛び石表を飛び越える", "処理": ["invalid_jump_targetをr3へ置いてexitへ飛ぶ", "飛び石表は命令ごとの b", "trap helperとexitは同じ番地"], "引数": ["count: Coreの命令数"], "戻り値": ["項目の列"], "副作用": [], "エラー": []}
def _ppc_tail(count):
    return [
        ("word", d_word(14, 3, 0, trap_result(TRAP_IDS["invalid_jump_target"], None))),
        ("b", "exit"),
        ("label", "jump_stubs"),
        *[("b", f"c_pc{k}") for k in range(count)],
        ("label", "trap_helper"),
        ("label", "exit"),
    ]


# {"責務": "PowerPC64の項目を、program全体の命令列にする(index_jumpは下ろす)", "処理": ["index_jumpは下ろしてから、他は符号化の前の形にする", "末尾に落ちて終わる部分と飛び石表を付ける"], "引数": ["items: 展開項目の列(pc<n>ラベル付き)", "mapping: 表", "count: Coreの命令数"], "戻り値": ["符号化の前の項目の列"], "副作用": [], "エラー": []}
def _ppc_program_entries(items, mapping, count):
    entries = []
    for item in items:
        if not isinstance(item, tuple) and item.opcode == "assam_index_jump":
            reg = item.operands[0]
            temp = next(r for r in mapping.resources.scratch if r != reg)
            entries += _ppc_index_jump_entries(
                _reg_number(reg), _reg_number(temp), count, len(entries)
            )
        else:
            entries += _ppc_entries([item])
    return entries + _ppc_tail(count)


def _ppc_words(entries, base=0):
    """2パスで番地を決めて、ビッグエンディアンの命令語にする。戻り値は(命令語, 終了の番地)。base は符号化した命令の絶対番地(飛び石表の番地に使う)。"""
    sizes = {"label": 0, "trapval": 10, "li": 9, "word": 1, "bc": 1, "b": 1, "addr": 9}
    address, labels = 0, {}
    for entry in entries:
        if entry[0] == "label":
            labels[entry[1]] = address
        address += 4 * sizes[entry[0]]
    words, pc = [], 0
    for entry in entries:
        kind = entry[0]
        if kind == "label":
            continue
        if kind == "word":
            words.append(entry[1])
        elif kind == "li":
            words.extend(li64(entry[1], entry[2]))
        elif (
            kind == "trapval"
        ):  # 戻り値をr3へ入れてtrap helperへ飛ぶ。bは先頭から10語目(9番目の添字)
            words.extend(li64(3, entry[1]))
            words.append(b_word(labels["trap_helper"] - (pc + 4 * 9)))
        elif kind == "bc":
            words.append(bc_word(entry[1], entry[2], labels[entry[3]] - pc))
        elif kind == "b":
            words.append(b_word(labels[entry[1]] - pc))
        elif kind == "addr":  # 絶対番地(base + 命令の位置)を rt に入れる
            words.extend(li64(entry[1], base + labels[entry[2]]))
        pc = 4 * len(words)
    return words, labels["exit"]


# {"責務": "PowerPC64の表の展開を符号化し、小さなエミュレータでCoreVMの観測と比べる検査", "処理": ["全プログラムについて、trap番号(r11)・枠・guestメモリのsha256を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["未対応の命令や未定義の除算は例外になり検査が失敗する"]}
class PowerPcSubsetTest(unittest.TestCase):
    # {"責務": "PowerPC64(ビッグエンディアン)の表の展開を符号化し、命令の一部だけを実行する小さなエミュレータでCoreVMの観測と比べる", "処理": ["Coreプログラムを展開し、命令語にする", "ppc64_subsetで実行する", "trap番号(r11)・枠・メモリのsha256を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["未対応の命令や未定義の除算は例外になり、検査が失敗する"]}
    def test_emulated_run_matches_core_vm(self):
        mapping = TargetMappingLoader().load(
            ROOT / "examples/targets/powerpc64-elfv2-v1.mapping.json"
        )
        expander = MappingExpander(mapping)
        for name, text in {
            **PROGRAMS,
            **JUMP_PROGRAMS,
            **GAP_PROGRAMS,
            **random_programs(),
        }.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = _run_vm(program)
                words, exit_address = _ppc_words(
                    _ppc_program_entries(
                        _index_labelled_items(program, expander),
                        mapping,
                        len(program.instructions),
                    ),
                    base=CODE,
                )
                memory = SubsetMemory({CODE: 0x1000, FRAME: 0x1000, GUEST: 0x1000})
                for index, word in enumerate(words):
                    memory.write(CODE + 4 * index, word.to_bytes(4, "big"))
                cpu = SubsetCpu(memory)
                for _, reserved, _ in entry_moves(
                    mapping.target, mapping.resources.abi
                ):
                    cpu.gpr[int(reserved[1:])] = _entry_value(reserved, mapping)
                cpu.run(CODE, CODE + exit_address)
                actual = (
                    cpu.gpr[3],
                    [
                        int.from_bytes(memory.read(FRAME_BASE + 8 * n, 8), "big")
                        for n in range(SLOTS)
                    ],
                    hashlib.sha256(memory.read(GUEST, MEMORY_BYTES)).hexdigest(),
                )
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
