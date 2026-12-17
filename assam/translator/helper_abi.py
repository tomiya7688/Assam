"""登録済みランタイムhelperの呼出し(hcall N)を、ターゲット別の命令項目に下ろす(試験用)。

設計: doc/jp/設計/ランタイムhelper契約.md §2・§8。出荷する対応表は変えない(hcallは表のまま
unknown_helper trapに下ろす、PRO-43)。この下ろしは、空でないhelper集合を渡した試験の道具だけが使う。
PowerPC64は範囲外で、ValueErrorにする。
"""

from __future__ import annotations

from collections.abc import Callable

from .expanded import ExpandedInstruction, FrameSlot
from .trap_ids import TrapIds
from .unsupported_error import UnsupportedCoreInstruction

# helperの引数にするCoreレジスタ(r1〜r6)の個数
ARGUMENT_COUNT = 6

# (architecture, profile) → helperの引数レジスタ名。各ISAのC呼出し規約の整数引数の順
HELPER_ARGUMENT_REGISTERS = {
    ("x86-64", "sysv-amd64"): ("rdi", "rsi", "rdx", "rcx", "r8", "r9"),
    ("aarch64", "linux-a64"): ("x0", "x1", "x2", "x3", "x4", "x5"),
    ("riscv64", "rv64im"): ("x10", "x11", "x12", "x13", "x14", "x15"),
}

# (architecture, profile) → helperの結果レジスタ名(r1用、r2用)
HELPER_RESULT_REGISTERS = {
    ("x86-64", "sysv-amd64"): ("rax", "rdx"),
    ("aarch64", "linux-a64"): ("x0", "x1"),
    ("riscv64", "rv64im"): ("x10", "x11"),
}

# (architecture, profile) → (枠からレジスタへ読む命令名, レジスタから枠へ書く命令名)。対応表と同じ名前
SLOT_OPCODES = {
    ("x86-64", "sysv-amd64"): ("mov_r64_slot", "mov_slot_r64"),
    ("aarch64", "linux-a64"): ("ldr_slot", "str_slot"),
    ("riscv64", "rv64im"): ("ld_slot", "sd_slot"),
}

# helper呼出しの項目名。operandは10進のhelper番号で、シンボルは assam_helper_<N>
HELPER_CALL_OPCODE = "assam_helper"
HELPER_SYMBOL_PREFIX = "assam_helper_"


# {"責務": "targetから(architecture, profile)の表の鍵を作る", "処理": ["targetのarchitectureとprofileを取り出して組にする"], "引数": ["target: 表のtarget設定"], "戻り値": ["(architecture, profile)の組"], "副作用": [], "エラー": []}
def _abi_key(target: dict) -> tuple:
    return (target.get("architecture"), target.get("profile"))


# {"責務": "ターゲットにhelper ABIがあるか判定する(PowerPC64など範囲外はFalse)", "処理": ["(architecture, profile)が引数レジスタの表にあるか確かめる"], "引数": ["target: 表のtarget設定"], "戻り値": ["ABIがあればTrue"], "副作用": [], "エラー": []}
def has_helper_abi(target: dict) -> bool:
    return _abi_key(target) in HELPER_ARGUMENT_REGISTERS


# {"責務": "ターゲットのhelper ABI(引数・結果レジスタと枠の読み書き命令名)を引く", "処理": ["(architecture, profile)で表を引く", "無ければ例外(PowerPC64を含む)"], "引数": ["target: 表のtarget設定"], "戻り値": ["(引数レジスタ名の列, 結果レジスタ名の列, 枠を読む命令名, 枠へ書く命令名)"], "副作用": [], "エラー": ["範囲外のターゲットはValueError"]}
def helper_abi(target: dict) -> tuple[tuple, tuple, str, str]:
    key = _abi_key(target)
    if key not in HELPER_ARGUMENT_REGISTERS:
        raise ValueError(f"no runtime helper ABI for {key}")
    load, store = SLOT_OPCODES[key]
    return HELPER_ARGUMENT_REGISTERS[key], HELPER_RESULT_REGISTERS[key], load, store


# {"責務": "helperのシンボル名を作る", "処理": ["番号を10進で接頭辞へ続ける"], "引数": ["number: helper番号"], "戻り値": ["assam_helper_<N>"], "副作用": [], "エラー": []}
def helper_symbol(number: int) -> str:
    return f"{HELPER_SYMBOL_PREFIX}{number}"


# {"責務": "登録済みhelper呼出し1回を、設計§8の手順(枠から引数へ・呼出し・結果を枠へ)の項目の列に下ろす", "処理": ["PowerPC64など範囲外ならValueError", "最後の命令なら、VMと同じくhelperを呼ぶ前のinvalid_jump_target trapだけを返す(書込みなし)", "r1〜r6を枠から引数レジスタへ読む", "assam_helper項目を置く", "呼出しの後にだけ、結果レジスタをr1・r2の枠へ書く"], "引数": ["target: 表のtarget設定", "frame_slot: (Core番号, access)からFrameSlotを返す関数(resources.frame_slot)", "number: helper番号", "index: hcall命令のindex", "count: プログラムの命令数"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["範囲外のターゲットはValueError"]}
def lower_helper_call(
    target: dict,
    frame_slot: Callable[[int, str], FrameSlot],
    number: int,
    index: int,
    count: int,
) -> list[ExpandedInstruction]:
    arguments, results, load, store = helper_abi(target)
    if index == count - 1:
        return [
            ExpandedInstruction(
                "assam_trap", (TrapIds.id_of("invalid_jump_target"),), index
            )
        ]
    items = [
        ExpandedInstruction(load, (register, frame_slot(core, "read")), index)
        for core, register in enumerate(arguments, start=1)
    ]
    items.append(ExpandedInstruction(HELPER_CALL_OPCODE, (number,), index))
    # 結果は呼出しの後にだけ書く(r1 ← 結果1、r2 ← 結果2)
    items.extend(
        ExpandedInstruction(store, (frame_slot(core, "write"), register), index)
        for core, register in enumerate(results, start=1)
    )
    return items


# {"責務": "命令がhelper集合に登録された番号へのhcallかを判定する", "処理": ["opcodeがhcallか確かめる", "オペランドの番号が集合にあるか確かめる"], "引数": ["instruction: Core命令", "helpers: 登録helper番号の集合"], "戻り値": ["登録済みhcallならTrue"], "副作用": [], "エラー": []}
def is_registered_hcall(instruction, helpers) -> bool:
    return instruction.opcode == "hcall" and instruction.operands[0].value in helpers


# {"責務": "登録済みhelperへのhcallを、ABIで下ろす(ABI判定を先に行う)", "処理": ["ターゲットにhelper ABIが無ければ理由つきでUnsupportedCoreInstructionにする(末尾判定より先)", "ABIがあればlower_helper_callで下ろす"], "引数": ["mapping: 検査済みTargetMapping", "instruction: 登録済みhelperのhcall", "index: 命令index", "count: プログラムの命令数"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["ABIの無いターゲットはUnsupportedCoreInstruction"]}
def lower_registered_hcall(mapping, instruction, index: int, count: int):
    number = instruction.operands[0].value
    target = mapping.target
    if not has_helper_abi(target):
        raise UnsupportedCoreInstruction(
            "hcall",
            index,
            f"registered helper {number} has no runtime helper ABI for target {_abi_key(target)}",
        )
    return lower_helper_call(target, mapping.resources.frame_slot, number, index, count)


# {"責務": "Core命令を展開する。登録済みhelperへのhcallだけ、helper呼出しに下ろす", "処理": ["hcallで番号がhelper集合にあればlower_registered_hcallを使う", "それ以外は通常のexpander(未登録はunknown_helper trapのまま)"], "引数": ["expander: MappingExpander", "instruction: Core命令", "index: 命令index", "count: プログラムの命令数", "helpers: 登録するhelper番号の集合(空なら通常どおり)"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["ABIの無いターゲットへの登録済みhcallはUnsupportedCoreInstruction"]}
def expand_with_helpers(expander, instruction, index: int, count: int, helpers=()):
    if is_registered_hcall(instruction, helpers):
        return lower_registered_hcall(expander.mapping, instruction, index, count)
    return expander.expand_instruction(instruction, index)
