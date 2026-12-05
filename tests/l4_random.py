"""L4の差分検査に使う、固定シードの乱数Coreプログラム。

全29命令を、境界値(0・±1・最小値・最大値・シフトの境界)と、範囲内・範囲外のメモリ操作、前方への分岐、
trap・hcallを混ぜて生成する。シードは固定なので、どの環境でも同じプログラムになる。
"""

import random

MEMORY_BYTES = 64
BOUNDARY = [
    0,
    1,
    2,
    3,
    -1,
    -2,
    7,
    63,
    64,
    65,
    255,
    256,
    0x7FFFFFFF,
    0x80000000,
    0xFFFFFFFF,
    1 << 32,
    (1 << 63) - 1,
    -(1 << 63),
    (1 << 64) - 1,
    0x123456789ABCDEF0,
]
ALU = ["add", "mul", "mulhu", "mulhs", "divu", "divs", "and", "xor", "shl", "shr"]
LOADS = ["ld8u", "ld8s", "ld16u", "ld16s", "ld32u", "ld32s", "ld64"]
STORES = ["st8", "st16", "st32", "st64"]
BRANCHES = ["brz", "brnz"]
# 作業用の番地レジスタ(r9)は、範囲内の番地(8)だけを持つ。r1〜r7は値を変える
ADDRESS_REGISTER = 9
VALUE_REGISTERS = list(range(1, 8))


# {"責務": "1つの境界値を選ぶ(一定割合で乱数の64bit値)", "処理": ["境界値の表から選ぶか、乱数を作る"], "引数": ["rng: 乱数生成器"], "戻り値": ["const用の整数"], "副作用": [], "エラー": []}
def boundary_value(rng):
    if rng.random() < 0.3:
        return rng.randrange(-(1 << 63), 1 << 64)
    return rng.choice(BOUNDARY)


# {"責務": "シードから1つのCoreプログラムの本文を作る", "処理": ["r1〜r7とr9を初期化する", "算術・メモリ・分岐・trapを混ぜる", "分岐の先のlabelを命令の前に置き、末尾にhaltを置く"], "引数": ["seed: 乱数の種", "length: 命令数"], "戻り値": ["Coreのテキスト"], "副作用": [], "エラー": []}
def random_program(seed, length=40):
    rng = random.Random(seed)
    lines = [f"const r{r}, {boundary_value(rng)}" for r in VALUE_REGISTERS]
    lines.append(f"const r{ADDRESS_REGISTER}, 8")
    body = []  # (命令の文字列, 分岐先の位置 or None)
    for position in range(length):
        kind = rng.random()
        if kind < 0.30:
            op = rng.choice(ALU)
            rd = rng.choice(VALUE_REGISTERS + [0])
            source = rng.choice(VALUE_REGISTERS + [0])
            # 除数は多くの場合0でない値(r9=8)にし、0除数のtrapだけを一部に留める
            divisor = (
                ADDRESS_REGISTER
                if op.startswith("div") and rng.random() < 0.8
                else rng.choice(VALUE_REGISTERS + [0])
            )
            body.append((f"{op} r{rd}, r{source}, r{divisor}", None))
        elif kind < 0.40:
            rd = rng.choice(VALUE_REGISTERS + [0])
            body.append((f"const r{rd}, {boundary_value(rng)}", None))
        elif kind < 0.55:
            op = rng.choice(LOADS)
            base = (
                ADDRESS_REGISTER if rng.random() < 0.97 else rng.choice(VALUE_REGISTERS)
            )
            body.append(
                (
                    f"{op} r{rng.choice(VALUE_REGISTERS)}, r{base}, {rng.randrange(0, 41)}",
                    None,
                )
            )
        elif kind < 0.68:
            op = rng.choice(STORES)
            base = (
                ADDRESS_REGISTER if rng.random() < 0.97 else rng.choice(VALUE_REGISTERS)
            )
            body.append(
                (
                    f"{op} r{rng.choice(VALUE_REGISTERS)}, r{base}, {rng.randrange(0, 41)}",
                    None,
                )
            )
        elif kind < 0.82:
            target = rng.randrange(position + 1, length + 1)
            body.append(
                (
                    f"{rng.choice(BRANCHES)} r{rng.choice(VALUE_REGISTERS + [0])}, t{target}",
                    target,
                )
            )
        elif (
            kind < 0.92 and rng.random() < 0.03
        ):  # trapとhcallは稀にだけ出す(多いと本文まで届かない)
            body.append(
                (
                    f"trap {rng.randrange(0, 5)}"
                    if rng.random() < 0.5
                    else f"hcall {rng.randrange(0, 1 << 32)}",
                    None,
                )
            )
        else:
            body.append(
                (f"const r{rng.choice(VALUE_REGISTERS)}, {rng.randrange(-8, 9)}", None)
            )
    labels = {target for _, target in body if target is not None}
    for position, (text, _) in enumerate(body):
        if position in labels:
            lines.append(f"t{position}:")
        lines.append(text)
    if length in labels:
        lines.append(f"t{length}:")
    lines.append("halt")
    return "\n".join(lines) + "\n"


# {"責務": "L4で使う乱数プログラムを、シードの範囲で作る", "処理": ["シードごとにrandom_programを作る"], "引数": ["count: 個数", "first: 最初のシード"], "戻り値": ["(名前, テキスト)の辞書"], "副作用": [], "エラー": []}
def random_programs(count=200, first=1000):
    return {
        f"random_{seed}": random_program(seed) for seed in range(first, first + count)
    }
