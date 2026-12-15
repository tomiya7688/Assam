"""実機検査(L4)で共通に使うCoreプログラムと、CoreVMの観測の形。

x86-64の実機検査(test_target_x86_64_native.py)と、エミュレータ検査(test_target_emulated.py)が同じ入力を使う。
"""

from assam.translator.entry import halt_result, trap_result
from assam.translator.trap_ids import TRAP_IDS

SLOTS = 26  # Core r1〜r26
MEMORY_BYTES = 64


# jal・jrを含むプログラム。index→アドレスの下ろし(PRO-39)を持つターゲットだけで検査する
JUMP_PROGRAMS = {
    # 戻り先は jal が書いた次命令のindex(halt)
    "call_and_return": "const r1, 7\njal r26, f\nhalt\nf:\nadd r1, r1, r1\njr r26\n",
    # 飛び先のindexが命令数を越える: invalid_jump_target
    "jump_to_end": "const r1, 3\njr r1\n",
    # 大きな値(範囲外): invalid_jump_target
    "jump_out_of_range": "const r1, 100\njr r1\nhalt\n",
    # 戻ってから続けて停止する
    "jal_then_halt": "const r1, 0\njal r2, skip\nhalt\nskip:\njr r2\n",
}


# {"責務": "CoreVMの観測を、実機と同じ形(trap番号・r1〜r26・メモリのsha256)にする", "処理": ["trapの種別を番号へ", "停止なら-1", "レジスタr1〜r26を取る"], "引数": ["observation: VMの観測dict"], "戻り値": ["(trap番号、r1〜r26の値の列、メモリのsha256)"], "副作用": [], "エラー": []}
def vm_view(observation):
    # 停止は halt_result、trapはtrap_result(番号・explicitのコード)。入口の戻り値と同じ規約
    if observation["status"] == "halted":
        code = halt_result()
    else:
        trap = observation["trap"]
        kind = trap["kind"] if isinstance(trap, dict) else trap
        # explicitはコード、unknown_helperは未登録の番号(PRO-43)をコードとして運ぶ
        payload = None
        if isinstance(trap, dict) and kind == "explicit":
            payload = trap.get("code")
        elif isinstance(trap, dict) and kind == "unknown_helper":
            payload = trap["id"]
        code = trap_result(TRAP_IDS[kind], payload)
    return (
        code,
        [int(v) for v in observation["registers"][1 : SLOTS + 1]],
        observation["memory_sha256"],
    )


PROGRAMS = {
    # 未登録のhelper番号: unknown_helperのtrapで、番号はコードとして運ばれる
    "helper_unknown": "const r1, 9\nhcall 7\nhalt\n",
    "helper_unknown_max": "const r1, 5\nhcall 4294967295\n",
    # helperの前の値は変わらない(副作用なし)
    "helper_no_side_effects": "const r1, 3\nconst r2, 4\nadd r3, r1, r2\nhcall 1\n",
    "arithmetic": "\n".join(
        [
            "const r1, 7",
            "const r2, 3",
            "add r3, r1, r2",
            "mul r4, r1, r2",
            "mulhu r5, r1, r2",
            "mulhs r6, r1, r2",
            "const r7, -5",
            "mulhs r8, r7, r2",
            "mulhu r9, r7, r2",
            "xor r10, r1, r7",
            "and r11, r1, r7",
            "const r12, -1",
            "add r13, r12, r12",
        ]
    )
    + "\n",
    "division": "\n".join(
        [
            "const r1, -9223372036854775808",
            "const r2, -1",
            "divs r3, r1, r2",
            "divu r4, r1, r2",
            "const r5, 4",
            "divs r6, r1, r5",
            "divu r7, r1, r5",
            "divs r8, r2, r5",
            "divu r9, r2, r5",
        ]
    )
    + "\n",
    "shifts": "\n".join(
        [
            "const r1, 1",
            "const r2, 65",
            "shl r3, r1, r2",
            "const r4, -1",
            "shr r5, r4, r1",
            "shl r6, r4, r2",
            "shr r7, r4, r0",
        ]
    )
    + "\n",
    "branches": "\n".join(
        [
            "const r1, 0",
            "brz r1, a",
            "const r2, 111",
            "a:",
            "const r3, 222",
            "const r4, 5",
            "brnz r4, b",
            "const r5, 9",
            "b:",
            "const r6, 1",
            "brz r0, c",
            "const r7, 4",
            "c:",
            "const r8, 2",
        ]
    )
    + "\n",
    "memory_round_trip": "\n".join(
        [
            "const r1, 8",
            "const r2, 77",
            "const r9, -2",
            "st64 r2, r1, 0",
            "ld64 r3, r1, 0",
            "st8 r9, r1, 9",
            "ld8u r4, r1, 9",
            "ld8s r5, r1, 9",
            "st16 r9, r1, 12",
            "ld16u r6, r1, 12",
            "ld16s r7, r1, 12",
            "st32 r2, r1, 20",
            "ld32u r8, r1, 20",
            "ld32s r10, r1, 20",
            "ld32s r12, r1, 16",
            "const r13, 0",
            "st64 r13, r1, 40",
        ]
    )
    + "\n",
    "memory_out_of_range": "\n".join(["const r1, 8", "const r2, 1", "st64 r2, r1, 56"])
    + "\n",
    "memory_wrap": "\n".join(["const r1, -4", "ld64 r2, r1, 0"]) + "\n",
    "write_to_r0": "\n".join(
        [
            "const r0, 99",
            "add r1, r0, r0",
            "const r2, 3",
            "brnz r0, d",
            "d:",
            "add r3, r2, r0",
        ]
    )
    + "\n",
    "divide_by_zero": "\n".join(
        ["const r1, 4", "const r2, 9", "divu r3, r2, r0", "const r4, 1"]
    )
    + "\n",
    "divs_by_zero": "\n".join(["const r1, 4", "divs r3, r1, r0"]) + "\n",
    "halt_after_arithmetic": "const r1, 7\nconst r2, 5\nadd r3, r1, r2\nhalt\n",
    "halt_immediately": "halt\n",
    "explicit_trap": "const r1, 9\ntrap 7\n",
    "explicit_trap_large": "const r1, 1\ntrap 4294967295\n",
    "explicit_trap_zero": "trap 0\n",
}


# L4のギャップ検査用プログラム。r1〜r26の全範囲、シフト・除算の境界、分岐と間接jump、メモリ境界とtrapの副作用を、Core文法どおりに書く
_REGISTER_RANGE_ALL_LINES = (
    [f"const r{i}, {i * 2654435761 - (1 << 40)}" for i in range(1, 27)]
    + [f"add r{i}, r{i}, r{i % 26 + 1}" for i in range(1, 27)]
    + [f"xor r{i}, r{i}, r0" for i in range(1, 27)]
    + ["halt"]
)
GAP_PROGRAMS = {
    "register_range_all": "\n".join(_REGISTER_RANGE_ALL_LINES) + "\n",
    "scratch_high_registers": "const r26, 9\nconst r25, 3\ndivu r1, r26, r25\ndivs r2, r26, r25\nmul r26, r26, r26\nshl r25, r26, r25\nshr r24, r25, r26\nmulhu r23, r26, r26\nmulhs r22, r26, r26\ndivu r26, r26, r26\ndivs r25, r25, r25\nhalt\n",
    "scratch_all_destinations": "const r1, -1\nconst r2, 65\nshl r1, r1, r2\nshr r2, r2, r2\nand r3, r3, r3\nxor r26, r1, r2\nhalt\n",
    "shift_boundary_63_64": "const r1, 1\nconst r2, 63\nconst r3, 64\nshl r4, r1, r2\nshr r5, r4, r2\nshl r6, r1, r3\nshr r7, r4, r3\nhalt\n",
    "division_min_by_minus_one_high": "const r26, -9223372036854775808\nconst r25, -1\ndivs r24, r26, r25\ndivu r23, r26, r25\nhalt\n",
    "jump_into_middle": "const r1, 3\njr r1\nconst r2, 9\nconst r3, 8\nhalt\n",
    "jump_chain": "const r1, 1\njal r26, f\nhalt\nf:\nadd r1, r1, r1\njal r25, g\njr r26\ng:\nadd r1, r1, r1\njr r25\n",
    # 飛び先が命令数の外（invalid_jump_target）。
    "jump_out_of_range_gap": "const r1, 100\njr r1\nhalt\n",
    "branch_to_end_label": "const r1, 0\nbrz r1, end\nconst r2, 5\nend:\nhalt\n",
    "branch_on_r0_not_taken": "brnz r0, z\nconst r1, 1\nz:\nhalt\n",
    "store_then_divide_trap": "const r1, 8\nconst r2, 77\nconst r3, 5\nst64 r2, r1, 0\nst8 r3, r1, 8\nadd r4, r2, r3\ndivu r5, r4, r0\n",
    "store_then_out_of_range_load": "const r1, 8\nconst r2, 77\nst64 r2, r1, 0\nld64 r3, r1, 52\n",
    "last_byte_access": "const r1, 56\nconst r2, -1\nst64 r2, r1, 0\nld8u r3, r1, 7\nld16s r4, r1, 6\nst8 r2, r1, 7\nld64 r5, r1, 0\nhalt\n",
    "first_byte_past_end_load": "const r1, 56\nld8u r2, r1, 8\n",
    "store_straddles_end_64": "const r1, 60\nconst r2, 1\nst64 r2, r1, 0\n",
    "store_straddles_end_32": "const r1, 61\nconst r2, 1\nst32 r2, r1, 0\nhalt\n",
    "address_wrap_negative_base": "const r1, -9223372036854775808\nst8 r0, r1, 0\n",
    "trap_after_writes": "const r1, 3\nconst r2, 9\nadd r3, r1, r2\ntrap 6\n",
    "unknown_helper_keeps_registers": "const r1, 4\nconst r26, 11\nhcall 12\nhalt\n",
}
