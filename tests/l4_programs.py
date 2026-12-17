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


# ランタイムhelper(H-1 add_carry・H-2 copy_checked)の呼出しを含むプログラム(設計: ランタイムhelper契約 §7)。
# 登録するhelper番号の集合は HELPER_SET。メモリは MEMORY_BYTES=64 なので、copy_checkedの元データは
# プログラムの中のstoreで16番地から置く(ゼロのメモリだけでは複写を検査できないため)
ADD_CARRY = 0xFFFF0001
COPY_CHECKED = 0xFFFF0002
UNREGISTERED_HELPER = 0xFFFF0003
HELPER_SET = frozenset({ADD_CARRY, COPY_CHECKED})

_SEED = "\n".join(
    [
        "const r20, 16",
        "const r21, 168496141",  # 0x0a0b0c0d
        "st32 r21, r20, 0",
        "const r22, 72340172838076673",  # 0x0101010101010101
        "st64 r22, r20, 8",
        "const r23, -1",
        "st64 r23, r20, 16",  # 32番地から0xff
    ]
)


# {"責務": "copy_checkedを1回呼ぶプログラムの文章を作る", "処理": ["元データを置いてから、r1=dst・r2=src・r3=lenを入れて呼ぶ", "tailがあれば続ける(既定はhalt)"], "引数": ["dst: 宛先番地", "src: 元の番地", "length: 長さ", "tail: 呼出しの後の命令(文字列)"], "戻り値": ["Core textの文字列"], "副作用": [], "エラー": []}
def _copy_program(dst, src, length, tail="halt\n"):
    return (
        _SEED
        + f"\nconst r1, {dst}\nconst r2, {src}\nconst r3, {length}\n"
        + f"hcall {COPY_CHECKED}\n{tail}"
    )


# {"責務": "r3〜r26に目印の値を入れてから呼ぶプログラムの先頭(clobber検査用)を作る", "処理": ["r3〜r26へ1000+番号を入れる"], "引数": [], "戻り値": ["Core textの文字列"], "副作用": [], "エラー": []}
def _clobber_prefix():
    return "".join(f"const r{n}, {1000 + n}\n" for n in range(3, 27))


HELPER_PROGRAMS = {
    "helper_add_carry_zero": f"const r1, 5\nconst r2, 7\nhcall {ADD_CARRY}\nhalt\n",
    "helper_add_carry_one": f"const r1, 18446744073709551615\nconst r2, 1\nhcall {ADD_CARRY}\nhalt\n",
    "helper_add_carry_max": f"const r1, 18446744073709551615\nconst r2, 18446744073709551615\nhcall {ADD_CARRY}\nhalt\n",
    # r3〜r26は呼出しをまたいで変わらない。結果(r1・r2)を次の呼出しの引数にもする
    "helper_clobber_add_carry": "const r1, 18446744073709551615\nconst r2, 1\n"
    + _clobber_prefix()
    + f"hcall {ADD_CARRY}\nhcall {ADD_CARRY}\nhalt\n",
    "helper_clobber_copy_checked": _clobber_prefix()
    + _SEED
    + f"\nconst r1, 40\nconst r2, 16\nconst r3, 12\nhcall {COPY_CHECKED}\nhcall {ADD_CARRY}\nhalt\n",
    "helper_copy_checked_ok": _copy_program(40, 16, 12),
    "helper_copy_checked_adjacent": _copy_program(20, 16, 4),
    "helper_copy_checked_max_length_out_of_range": _copy_program(0, 0, 256),
    "helper_copy_checked_too_long": _copy_program(40, 16, 257),
    "helper_copy_checked_check_order": _copy_program(4090, 4090, 257),
    "helper_copy_checked_src_range": _copy_program(40, 60, 8),
    "helper_copy_checked_dst_range": _copy_program(60, 16, 8),
    "helper_copy_checked_wrap_range": _copy_program(40, 18446744073709551612, 8),
    "helper_copy_checked_overlap": _copy_program(18, 16, 4),
    "helper_copy_checked_overlap_same": _copy_program(16, 16, 4),
    "helper_copy_checked_zero_payload": _copy_program(5000, 5000, 0),
    "helper_copy_checked_trap_explicit": _copy_program(
        40, 16, 257, "brnz r1, fail\nhalt\nfail:\ntrap 1\n"
    ),
    # 登録済みのhcallが最後の命令: helperを呼ぶ前にinvalid_jump_target(副作用なし)
    "helper_last_instruction_add_carry": f"const r1, 5\nconst r2, 7\nhcall {ADD_CARRY}\n",
    "helper_last_instruction_copy_checked": _copy_program(40, 16, 12, ""),
    # 未登録の番号: unknown_helper(試験の実行では未登録のhelperは呼ばれない)
    "helper_unregistered_number": f"const r1, 9\nhcall {UNREGISTERED_HELPER}\nhalt\n",
    "helper_unregistered_copy_checked": _copy_program(40, 16, 4),
}

# 実行ごとに登録集合を変えるプログラム(名前→集合)。ここに無い名前は HELPER_SET を使う
HELPER_SET_OVERRIDES = {
    "helper_unregistered_copy_checked": frozenset({ADD_CARRY}),
}

# 各プログラムで、実際にhelperが呼ばれる回数(0は呼ばれない)。実機側の呼出し回数と照合する
HELPER_EXPECTED_CALLS = {
    "helper_add_carry_zero": 1,
    "helper_add_carry_one": 1,
    "helper_add_carry_max": 1,
    "helper_clobber_add_carry": 2,
    "helper_clobber_copy_checked": 2,
    "helper_copy_checked_ok": 1,
    "helper_copy_checked_adjacent": 1,
    "helper_copy_checked_max_length_out_of_range": 1,
    "helper_copy_checked_too_long": 1,
    "helper_copy_checked_check_order": 1,
    "helper_copy_checked_src_range": 1,
    "helper_copy_checked_dst_range": 1,
    "helper_copy_checked_wrap_range": 1,
    "helper_copy_checked_overlap": 1,
    "helper_copy_checked_overlap_same": 1,
    "helper_copy_checked_zero_payload": 1,
    "helper_copy_checked_trap_explicit": 1,
    "helper_last_instruction_add_carry": 0,
    "helper_last_instruction_copy_checked": 0,
    "helper_unregistered_number": 0,
    "helper_unregistered_copy_checked": 0,
}


# {"責務": "helperプログラム1つの登録集合を返す", "処理": ["個別の指定があればそれ、無ければHELPER_SET"], "引数": ["name: プログラム名"], "戻り値": ["helper番号の集合"], "副作用": [], "エラー": []}
def helper_set_for(name):
    return HELPER_SET_OVERRIDES.get(name, HELPER_SET)
