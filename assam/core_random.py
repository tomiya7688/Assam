"""Core v1の乱数プログラム生成と、失敗ケースの縮小。

固定シードで同じプログラムを作る。生成器は全29命令を、境界値・範囲内外のメモリ操作・前方の分岐・稀なtrapとhcallを混ぜて作る。
tests/l4_random.py と開発者コマンド（`assam core random`・`assam core shrink`）が使う。
"""

from __future__ import annotations

import random

from .core_syntax_error import CoreSyntaxError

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


# {"責務": "乱数プログラム1つから、期待値つき実行ケース(conformance)のdictを作る", "処理": ["生成器でテキストを作る", "conformance_tools.new_caseで観測を期待値として埋める"], "引数": ["seed: 乱数の種", "case_id: ケースのid", "length: 命令数", "memory_bytes: メモリ量"], "戻り値": ["ケースのdict"], "副作用": [], "エラー": ["idが空ならValueError"]}
def random_case(
    seed: int, case_id: str, *, length: int = 40, memory_bytes: int = MEMORY_BYTES
) -> dict:
    from .conformance_tools import new_case

    return new_case(
        case_id,
        random_program(seed, length),
        category="execution",
        description=f"乱数プログラム（seed={seed}, 命令数={length}）から作った実行ケース",
        memory_bytes=memory_bytes,
    )


# {"責務": "観測の条件（status・trap種別）を満たすかを調べる述語を作る", "処理": ["statusとtrap種別を指定されたものと比べる", "指定していない項目は見ない"], "引数": ["status: 期待するstatus(省略可)", "trap: 期待するtrap種別(省略可)", "max_steps: 上限"], "戻り値": ["テキストを受け取り真偽を返す関数"], "副作用": [], "エラー": []}
def observation_predicate(
    *, status: str | None = None, trap: str | None = None, max_steps: int = 10000
):
    def predicate(text: str) -> bool:
        from .core_parser import CoreParser
        from .core_vm import CoreVM

        observation = CoreVM(CoreParser().parse(text), max_steps=max_steps).run()
        if status is not None and observation["status"] != status:
            return False
        return trap is None or observation.get("trap", {}).get("kind") == trap

    return predicate


# {"責務": "失敗を保つ最小のテキストを探す（命令の行を1つずつ削り、条件を保つ削除だけ残す）", "処理": ["命令行を後ろから1つずつ削って述語を調べる", "述語が偽になる・構文が壊れる削除は戻す", "変化がなくなるまで繰り返す"], "引数": ["text: 元のテキスト", "still_fails: テキストを受け取り失敗が残るかを返す関数"], "戻り値": ["縮小後のテキスト"], "副作用": [], "エラー": ["元のテキストが条件を満たさなければValueError"]}
def shrink(text: str, still_fails) -> str:
    def holds(candidate: str) -> bool:
        try:
            return bool(still_fails(candidate))
        except (CoreSyntaxError, ValueError):
            # 構文が壊れた候補や、VMが受け付けない候補は失敗を保たない
            return False

    if not holds(text):
        raise ValueError("the original text does not satisfy the condition")
    lines = text.splitlines()
    changed = True
    while changed:
        changed = False
        for index in range(len(lines) - 1, -1, -1):
            if lines[index].endswith(":") or lines[index] == "halt":
                continue
            candidate_lines = lines[:index] + lines[index + 1 :]
            candidate = "\n".join(candidate_lines) + "\n"
            if holds(candidate):
                lines = candidate_lines
                changed = True
    return "\n".join(lines) + "\n"
