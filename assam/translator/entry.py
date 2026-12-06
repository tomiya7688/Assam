"""ABIの入口(entry stub)が、予約資源へ値を移す順序を、表の資源宣言から作る。

枠の基底・memory_base・memory_limit は、ターゲットのC呼出し規約の先頭3引数として渡され、
入口で予約レジスタへ移される(PRO-35)。表は値を知らないので、移し方は表の資源宣言から決める。
"""

# 入口で受け取る順序(表の資源の鍵)。引数の順と一致させる
ENTRY_KEYS = ("frame", "memory_base", "memory_limit")

# (architecture, profile) → 戻り値のレジスタ名。trap helperは、trapの番号をここへ残して入口から戻る(PRO-36)
RETURN_REGISTERS = {
    ("x86-64", "sysv-amd64"): "rax",
    ("aarch64", "linux-a64"): "x0",
    ("riscv64", "rv64im"): "x10",
    ("powerpc64", "elfv2"): "r3",
}

# (architecture, profile) → 先頭3引数のレジスタ名。C呼出し規約の整数引数の順
ARGUMENT_REGISTERS = {
    ("x86-64", "sysv-amd64"): ("rdi", "rsi", "rdx"),
    ("aarch64", "linux-a64"): ("x0", "x1", "x2"),
    ("riscv64", "rv64im"): ("x10", "x11", "x12"),
    ("powerpc64", "elfv2"): ("r3", "r4", "r5"),
}


# {"責務": "ターゲットの先頭3引数のレジスタ名を返す", "処理": ["(architecture, profile)で表を引く", "無ければ例外"], "引数": ["target: 表のtarget設定"], "戻り値": ["3つのレジスタ名のタプル"], "副作用": [], "エラー": ["未知のターゲットはValueError"]}
def argument_registers(target: dict) -> tuple[str, str, str]:
    key = (target.get("architecture"), target.get("profile"))
    if key not in ARGUMENT_REGISTERS:
        raise ValueError(f"no entry argument convention for {key}")
    return ARGUMENT_REGISTERS[key]


# {"責務": "入口で、予約資源へ引数を移す順序を作る", "処理": ["鍵の順に、予約レジスタと引数レジスタを対にする", "後の引数を先に上書きする並びを拒否する"], "引数": ["target: 表のtarget設定", "abi: resources.abiの値(frame・memory_base・memory_limit)"], "戻り値": ["(鍵, 予約レジスタ, 引数レジスタ)の列"], "副作用": [], "エラー": ["鍵が無い、または後の引数を上書きする並びはValueError"]}
def entry_moves(target: dict, abi: dict) -> list[tuple[str, str, str]]:
    arguments = argument_registers(target)
    missing = [key for key in ENTRY_KEYS if key not in abi]
    if missing:
        raise ValueError(f"resources.abi lacks {missing}")
    moves = [(key, abi[key], arguments[index]) for index, key in enumerate(ENTRY_KEYS)]
    for index, (key, reserved, _) in enumerate(moves):
        later_sources = {argument for _, _, argument in moves[index + 1 :]}
        if reserved in later_sources:
            raise ValueError(
                f"moving {key} into {reserved} would overwrite a later argument"
            )
    return moves


# {"責務": "trap helperが、trapの番号を戻り値のレジスタへ移す命令の並びを作る", "処理": ["第1引数と戻り値のレジスタが同じなら移し不要で空を返す", "違えば(戻り値, 第1引数)の移しを1つ返す"], "引数": ["target: 表のtarget設定"], "戻り値": ["(移し先, 移し元)の列(空なら移し不要)"], "副作用": [], "エラー": ["戻り値の規約が無いターゲットはValueError"]}
def trap_helper_moves(target: dict) -> list[tuple[str, str]]:
    key = (target.get("architecture"), target.get("profile"))
    if key not in RETURN_REGISTERS:
        raise ValueError(f"no return convention for {key}")
    destination = RETURN_REGISTERS[key]
    source = argument_registers(target)[0]
    return [] if destination == source else [(destination, source)]


# halt は戻り値 -1 で終わる。観測のhaltedも-1に対応する(PRO-37)
EXIT_HALT = -1
# explicit trap は、番号を下位8bit、コードを上位へ入れる。コードは符号付き56bitに収まる必要がある(PRO-37)
CODE_SHIFT = 8
MASK64 = (1 << 64) - 1


# {"責務": "trapの戻り値(入口から返す64bit値)を作る", "処理": ["番号を下位8bitに置く", "explicitならコードを上位へ置く", "符号付き56bitを超えるコードは拒否する", "64bitに収めて返す"], "引数": ["trap_id: TRAP_IDSの番号", "code: explicitのコード(無ければNone)"], "戻り値": ["64bitに収めた戻り値"], "副作用": [], "エラー": ["コードが56bitを超えるとValueError"]}
def trap_result(trap_id: int, code: int | None = None) -> int:
    if code is None:
        return trap_id & MASK64
    if not -(1 << 55) <= code < (1 << 55):
        raise ValueError(f"explicit trap code {code} does not fit in 56 signed bits")
    return ((code << CODE_SHIFT) | trap_id) & MASK64


# {"責務": "停止の戻り値(入口から返す64bit値)を作る", "処理": ["EXIT_HALTを64bitに収める"], "引数": [], "戻り値": ["64bitに収めた停止の戻り値"], "副作用": [], "エラー": []}
def halt_result() -> int:
    return EXIT_HALT & MASK64
