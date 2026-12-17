"""x86-64 の対応表(枠方式)を、実機のx86-64上でGNU asで組んで実行し、CoreVMの観測と比べる検査(L4)。

メモリ命令は対象外: 表の番地は guest の基底を足さない(ABI未決)ため、ここでは検査しない。
hcall・jal・jr・halt・trap は対象外。ただしhelper集合を渡した場合の登録済みhcallは、
C側のhelper(assam_helper_<N>)を呼ぶ形で検査する(出荷する表のhcallはunknown_helper trapのまま、PRO-43)。x86-64以外、またはgcc/asが無い環境ではskipし、理由を残す。
"""

import hashlib
import platform
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.core_vm import CoreVM
from assam.translator import MappingExpander, TargetMappingLoader
from assam.translator.entry import (
    entry_moves,
    halt_result,
    trap_helper_moves,
    trap_result,
)
from assam.translator.expanded import FrameSlot
from assam.translator.helper_abi import expand_with_helpers, helper_symbol
from assam.translator.trap_ids import TRAP_IDS
from l4_random import random_programs
from l4_programs import (
    GAP_PROGRAMS,
    HELPER_EXPECTED_CALLS,
    HELPER_PROGRAMS,
    JUMP_PROGRAMS,
    MEMORY_BYTES,
    PROGRAMS,
    SLOTS,
    helper_set_for,
    vm_view,
)

TABLE = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "targets"
    / "x86-64-sysv-v1.mapping.json"
)

# 表の命令名 → GNU as (Intel構文)。枠の番地はrbp相対のqword
FORMS = {
    "mov_r64_imm64": "movabs {0}, {1}",
    "mov_r64_r64": "mov {0}, {1}",
    "mov_r64_slot": "mov {0}, qword ptr {1}",
    "mov_slot_r64": "mov qword ptr {0}, {1}",
    "add_r64_r64": "add {0}, {1}",
    "add_r64_imm32": "add {0}, {1}",
    "add_r64_slot": "add {0}, qword ptr {1}",
    "and_r64_slot": "and {0}, qword ptr {1}",
    "xor_r64_slot": "xor {0}, qword ptr {1}",
    "imul_r64_slot": "imul {0}, qword ptr {1}",
    "mul_slot": "mul qword ptr {0}",
    "imul1_slot": "imul qword ptr {0}",
    "xor_r64_r64": "xor {0}, {1}",
    "div_r64": "div {0}",
    "idiv_r64": "idiv {0}",
    "cqo": "cqo",
    "neg_r64": "neg {0}",
    "shl_r64_cl": "shl {0}, cl",
    "shr_r64_cl": "shr {0}, cl",
    "test_r64_r64": "test {0}, {1}",
    "cmp_r64_r64": "cmp {0}, {1}",
    "cmp_r64_imm8": "cmp {0}, {1}",
    "cmp_slot_imm8": "cmp qword ptr {0}, {1}",
    "jnz": "jnz {0}",
    "jz": "jz {0}",
    "je": "je {0}",
    "jne": "jne {0}",
    "jb": "jb {0}",
    "jmp": "jmp {0}",
}
JUMPS = {"jnz", "jz", "je", "jne", "jb", "jmp"}
# メモリ命令。ロードは(dest, base, disp)、ストアは(base, disp, src)の順
MEM_FORMS = {
    "movzx_r64_m8": "movzx {d64}, byte ptr [{b}+{o}]",
    "movsx_r64_m8": "movsx {d64}, byte ptr [{b}+{o}]",
    "movzx_r64_m16": "movzx {d64}, word ptr [{b}+{o}]",
    "movsx_r64_m16": "movsx {d64}, word ptr [{b}+{o}]",
    "mov_r32_m32": "mov {d32}, dword ptr [{b}+{o}]",
    "movsxd_r64_m32": "movsxd {d64}, dword ptr [{b}+{o}]",
    "mov_r64_m64": "mov {d64}, qword ptr [{b}+{o}]",
    "mov_m8_r8": "mov byte ptr [{b}+{o}], {d8}",
    "mov_m16_r16": "mov word ptr [{b}+{o}], {d16}",
    "mov_m32_r32": "mov dword ptr [{b}+{o}], {d32}",
    "mov_m64_r64": "mov qword ptr [{b}+{o}], {d64}",
}
# 64bitの名前から各幅の名前へ(scratchのうちメモリの値に使うのはrax)
SUB = {
    "rax": {64: "rax", 32: "eax", 16: "ax", 8: "al"},
    "rdx": {64: "rdx", 32: "edx", 16: "dx", 8: "dl"},
    "rcx": {64: "rcx", 32: "ecx", 16: "cx", 8: "cl"},
    "r10": {64: "r10", 32: "r10d", 16: "r10w", 8: "r10b"},
    "r11": {64: "r11", 32: "r11d", 16: "r11w", 8: "r11b"},
}


class NotNative(Exception):
    """この項目は実機検査の対象外(理由つき)。"""


# {"責務": "展開された1項目をGNU asのIntel構文の1行にする", "処理": ["枠の番地はrbp相対", "局所ラベルはそのまま、Coreラベルはcore_接頭辞", "trapは第1引数(edi)に種別番号を入れてtrap helperへ飛ぶ", "登録済みhelperはcall assam_helper_<N>", "対象外の項目はNotNative"], "引数": ["item: ExpandedInstruction"], "戻り値": ["asの行の列"], "副作用": [], "エラー": ["対象外はNotNative"]}
def format_item(item) -> list[str]:
    if item.opcode in MEM_FORMS:
        if item.opcode.startswith("mov_m"):
            base, disp, src = item.operands
        else:
            src, base, disp = item.operands
        regs = {f"d{w}": SUB[src][w] for w in (64, 32, 16, 8)}
        return ["  " + MEM_FORMS[item.opcode].format(b=base, o=disp, **regs)]
    if item.opcode == "label":
        return [f"{_label(item.operands[0])}:"]
    if item.opcode == "assam_trap":
        code = item.operands[1] if len(item.operands) > 1 else None
        return [
            f"movabs rdi, {trap_result(item.operands[0], code):#x}",
            "jmp .Ltrap",
        ]  # 第1引数に戻り値を入れてtrap helperへ
    if item.opcode == "assam_halt":
        return [f"movabs rdi, {halt_result():#x}", "jmp .Ltrap"]
    if item.opcode == "assam_helper":
        # 引数は枠から読み済み。rspは入口の3回のpushで16byte境界にある(call直前の規約を満たす)
        return [f"  call {helper_symbol(item.operands[0])}"]
    if item.opcode not in FORMS:
        raise NotNative(f"{item.opcode} is not covered by the native check")
    args = []
    for operand in item.operands:
        if isinstance(operand, FrameSlot):
            args.append(f"[rbp{operand.offset:+d}]")
        elif isinstance(operand, int):
            args.append(str(operand))
        else:
            args.append(_label(operand) if item.opcode in JUMPS else str(operand))
    return ["  " + FORMS[item.opcode].format(*args)]


# {"責務": "ラベル名をasの名前にする", "処理": ["局所ラベル(L<n>.で始まる)はそのまま", "Coreラベルはcore_接頭辞を付ける"], "引数": ["name: 名前"], "戻り値": ["asの名前"], "副作用": [], "エラー": []}
def _label(name: str) -> str:
    if name.startswith("L") and "." in name and name.split(".", 1)[0][1:].isdigit():
        return name
    return f"core_{name}"


# {"責務": "index_jumpを下ろす命令列を作る(範囲検査・飛び石表への間接ジャンプ、PRO-39)", "処理": ["範囲外ならinvalid_jump_targetのtrapへ", "飛び石表の番地(.Lstubs)を一時レジスタに入れる", "値を5倍して表の番地に足し、そこへ飛ぶ"], "引数": ["reg: 飛び先のindexを持つレジスタ", "temp: 一時に使う別のレジスタ", "count: Coreの命令数", "site: 命令index(局所ラベルを一意にする)"], "戻り値": ["asの行の列"], "副作用": [], "エラー": []}
def index_jump_lines(reg: str, temp: str, count: int, site: int) -> list[str]:
    ok = f".Lidx{site}_ok"
    return [
        f"  cmp {reg}, {count}",
        f"  jb {ok}",
        f"  movabs rdi, {trap_result(TRAP_IDS['invalid_jump_target'], None):#x}",
        "  jmp .Ltrap",
        f"{ok}:",
        f"  lea {temp}, [rip + .Lstubs]",
        f"  imul {reg}, {reg}, 5",
        f"  add {reg}, {temp}",
        f"  jmp {reg}",
    ]


# {"責務": "飛び石表を作る。各Core命令は固定長5byteの jmp rel32 で、その命令の先頭へ飛ぶ", "処理": ["先頭に.Lstubsを置く", "命令ごとに e9 と相対の番地(.long の位置から4byte先を基準)を置く"], "引数": ["count: Coreの命令数"], "戻り値": ["asの行の列"], "副作用": [], "エラー": []}
def stub_lines(count: int) -> list[str]:
    lines = [".Lstubs:"]
    for k in range(count):
        lines += ["  .byte 0xe9", f"  .long .Lpc{k} - . - 4"]
    return lines


# {"責務": "Core Programを、展開した表でx86-64のasソースにする", "処理": ["命令ごとに展開し、先頭でCoreラベルを置く", "末尾を越えたらinvalid_jump_targetのtrapにする(CoreVMと同じ)"], "引数": ["program: Core Program", "expander: MappingExpander", "helpers: 登録済みhelper番号の集合(既定は空=通常の展開)"], "戻り値": ["asソース文字列"], "副作用": [], "エラー": ["対象外はNotNative"]}
def emit_assembly(program, expander, helpers=frozenset()) -> str:
    # 入口の移し方は表の資源宣言から作る(assam/translator/entry.py)
    mapping = expander.mapping
    entry_lines = [
        f"  mov {reserved}, {argument}"
        for _, reserved, argument in entry_moves(mapping.target, mapping.resources.abi)
    ]
    helper_lines = [
        f"  mov {destination}, {source}"
        for destination, source in trap_helper_moves(mapping.target)
    ]
    positions: dict[int, list[str]] = {}
    for name, position in program.labels.items():
        positions.setdefault(position, []).append(name)
    body = []
    for index, instruction in enumerate(program.instructions):
        for name in positions.get(index, []):
            body.append(f"{_label(name)}:")
        body.append(f".Lpc{index}:")  # 飛び石表が飛ぶ先(命令の先頭)
        for item in expand_with_helpers(
            expander, instruction, index, len(program.instructions), helpers
        ):
            if item.opcode == "assam_index_jump":
                reg = item.operands[0]
                temp = next(name for name in mapping.resources.scratch if name != reg)
                body.extend(
                    index_jump_lines(reg, temp, len(program.instructions), index)
                )
                continue
            body.extend(format_item(item))
    for name in positions.get(len(program.instructions), []):
        body.append(f"{_label(name)}:")
    # 末尾を越えて進むことはCoreVMではinvalid_jump_target(番号2)のtrapになる。実機も同じ番号にする
    body.append(
        f"mov edi, {TRAP_IDS['invalid_jump_target']}"
    )  # 落ちて終わる: 同じtrap helperへ
    return "\n".join(
        [
            ".intel_syntax noprefix",
            ".text",
            ".globl run_core",
            "run_core:",
            "  push rbp",
            "  push r14",
            "  push r15",
            *entry_lines,
            *body,
            ".Ltrap:",  # trap helper: 第1引数の番号を戻り値(rax)へ移す
            *helper_lines,
            ".Lexit:",
            "  pop r15",
            "  pop r14",
            "  pop rbp",
            "  ret",
            *stub_lines(len(program.instructions)),
            '.section .note.GNU-stack,"",@progbits',
            "",
        ]
    )


DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SLOTS 26
#define MEMORY_BYTES 64
extern int64_t run_core(uint64_t *rbp, uint8_t *membase, uint64_t memlimit);

/* ランタイムhelper(登録表 H-1 add_carry・H-2 copy_checked)のC実装。SysV: 結果の2語はrax:rdx */
typedef struct { uint64_t r1, r2; } helper_result;
static uint8_t *g_memory;
static uint64_t g_memory_bytes;
unsigned g_helper_calls;
unsigned g_helper_misaligned;

/* 呼出しの数え上げと、スタックの16byte整列の検査。-O0はrbpを枠にするので、
   __builtin_frame_address(0)は関数先頭のpush rbp後のrsp(呼出し直前に16byte境界なら16の倍数)に等しい */
static void helper_enter(void) {
    g_helper_calls++;
    if (((uintptr_t)__builtin_frame_address(0)) % 16 != 0) g_helper_misaligned++;
}

static int in_range(uint64_t ea, uint64_t width) {
    if (width == 0) return 1;
    return ea <= g_memory_bytes && width <= g_memory_bytes - ea;
}

helper_result assam_helper_4294901761(uint64_t a1, uint64_t a2, uint64_t a3,
                                      uint64_t a4, uint64_t a5, uint64_t a6) {
    helper_result out;
    helper_enter();
    out.r1 = a1 + a2;
    out.r2 = out.r1 < a1 ? 1 : 0;
    return out;
}

helper_result assam_helper_4294901762(uint64_t a1, uint64_t a2, uint64_t a3,
                                      uint64_t a4, uint64_t a5, uint64_t a6) {
    helper_result out = {0, 0};
    uint64_t dst = a1, src = a2, len = a3;
    helper_enter();
    if (len > 256) { out.r1 = 1; return out; }
    if (len > 0) {
        if (!in_range(src, len) || !in_range(dst, len)) { out.r1 = 2; return out; }
        if (src < dst + len && dst < src + len) { out.r1 = 3; return out; }
        memcpy(g_memory + dst, g_memory + src, len);
    }
    out.r2 = len;
    return out;
}

int main(void) {
    uint64_t frame[64] = {0};
    uint64_t *rbp = frame + 2;  /* rbp-8 は0の枠、rbp-16 は捨て枠、rbp+8*(n-1) は Core rn */
    uint8_t mem[MEMORY_BYTES] = {0};
    g_memory = mem;
    g_memory_bytes = MEMORY_BYTES;
    int64_t code = run_core(rbp, mem, MEMORY_BYTES);
    printf("%llu\n", (unsigned long long)code);
    for (int n = 1; n <= SLOTS; n++) printf("%llu\n", (unsigned long long)rbp[n - 1]);
    for (int i = 0; i < MEMORY_BYTES; i++) printf("%u\n", (unsigned)mem[i]);
    printf("%u\n%u\n", g_helper_calls, g_helper_misaligned);
    return 0;
}
"""


# {"責務": "asソースを組んで実行し、trap番号・r1〜r26の値・メモリのsha256に加え、helperの呼出し回数と整列違反の回数を得る", "処理": ["作業ディレクトリに書く", "gccで組んで実行する", "出力を読み、末尾2語をhelperの統計として分ける"], "引数": ["assembly: asソース", "workdir: 作業ディレクトリ"], "戻り値": ["((trap番号、Core r1〜r26の値の列、メモリのsha256), helper呼出し回数, スタック整列違反の回数)"], "副作用": ["一時ファイルを作り、実行する"], "エラー": ["組立・実行の失敗はCalledProcessError"]}
def run_native_detail(assembly: str, workdir: Path):
    (workdir / "core.s").write_text(assembly, encoding="utf-8")
    (workdir / "driver.c").write_text(DRIVER, encoding="utf-8")
    subprocess.run(
        [
            "gcc",
            "-O0",
            "-no-pie",
            "-o",
            str(workdir / "run"),
            str(workdir / "driver.c"),
            str(workdir / "core.s"),
        ],
        check=True,
        capture_output=True,
    )
    out = subprocess.run(
        [str(workdir / "run")], check=True, capture_output=True, text=True
    ).stdout.split()
    values = [int(v) for v in out]
    memory = bytes(values[1 + SLOTS : 1 + SLOTS + MEMORY_BYTES])
    observed = (
        values[0],
        values[1 : 1 + SLOTS],
        hashlib.sha256(memory).hexdigest(),
    )
    return observed, values[-2], values[-1]


# {"責務": "asソースを組んで実行し、trap番号と r1〜r26 の値を得る", "処理": ["run_native_detailを呼び、helperの統計を捨てる"], "引数": ["assembly: asソース", "workdir: 作業ディレクトリ"], "戻り値": ["(trap番号、Core r1〜r26の値の列、メモリのsha256)"], "副作用": ["一時ファイルを作り、実行する"], "エラー": ["組立・実行の失敗はCalledProcessError"]}
def run_native(assembly: str, workdir: Path):
    return run_native_detail(assembly, workdir)[0]


@unittest.skipUnless(
    platform.machine() == "x86_64", "L4 x86-64 check needs an x86-64 host"
)
@unittest.skipUnless(
    shutil.which("gcc") and shutil.which("as"), "L4 x86-64 check needs gcc and as"
)
class X86NativeAgreementTest(unittest.TestCase):
    # {"責務": "表の展開を実機で実行し、CoreVMの観測と一致することを検査する(L4、対象の範囲)", "処理": ["表を読む", "各プログラムを展開してasにする", "組んで実行し、VMの観測と比べる"], "引数": [], "戻り値": [], "副作用": ["一時ディレクトリに組立物を作る"], "エラー": []}
    def test_native_run_matches_core_vm(self):
        mapping = TargetMappingLoader().load(TABLE)
        expander = MappingExpander(mapping)
        for name, text in {
            **PROGRAMS,
            **JUMP_PROGRAMS,
            **GAP_PROGRAMS,
            **random_programs(),
        }.items():
            with self.subTest(program=name):
                program = CoreParser().parse(text)
                expected = vm_view(
                    CoreVM(
                        program,
                        memory_bytes=MEMORY_BYTES,
                        segments=[],
                        max_steps=10_000,
                    ).run()
                )
                with tempfile.TemporaryDirectory() as directory:
                    actual = run_native(
                        emit_assembly(program, expander), Path(directory)
                    )
                self.assertEqual(actual, expected)

    # {"責務": "登録済みhelperの呼出しを実機で実行し、CoreVM(helper集合つき)の観測と一致し、helperが実際に呼ばれ、スタックが整列していることを検査する", "処理": ["helperプログラムごとに集合つきで展開してasにする", "C側のhelperを呼ぶ組立てを実行する", "観測・呼出し回数・整列違反0を確かめる"], "引数": [], "戻り値": [], "副作用": ["一時ディレクトリに組立物を作る"], "エラー": []}
    def test_native_helper_run_matches_core_vm(self):
        mapping = TargetMappingLoader().load(TABLE)
        expander = MappingExpander(mapping)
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
                with tempfile.TemporaryDirectory() as directory:
                    actual, calls, misaligned = run_native_detail(
                        emit_assembly(program, expander, helpers), Path(directory)
                    )
                self.assertEqual(actual, expected)
                # helperが本当に呼ばれた(空振りでない)こと
                self.assertEqual(calls, HELPER_EXPECTED_CALLS[name])
                self.assertEqual(misaligned, 0)


if __name__ == "__main__":
    unittest.main()
