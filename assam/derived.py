"""Assam(アセンブラ)の派生命令を、Core基底の命令列へ展開する(PRO-28)。

派生はCoreの命令ではない。アセンブラの読み込み時に基底の列へ展開する。Coreの検査・実行・対応表は基底だけを見る。
一時レジスタはr24〜r31の8本。派生の展開は、宛先以外の値を変えない(一時を除く)。
"""

from __future__ import annotations

from .ir import Immediate, Instruction, Program, Register

TEMP_BASE = 24
TEMP_COUNT = 8
POOL = [Register(TEMP_BASE + i) for i in range(TEMP_COUNT)]
ZERO = Register(0)
MIN_VALUE = -(2**63)


# {"責務": "派生命令の名前とoperand種別(アセンブラの読み込み用)を返す", "処理": ["派生ごとの種別の列を作る"], "引数": [], "戻り値": ["名前から種別の列の辞書"], "副作用": [], "エラー": []}
def derived_operand_kinds() -> dict[str, list[str]]:
    reg3 = ["register", "register", "register"]
    branch = ["register", "register", "symbol"]
    return {
        "mov": ["register", "register"],
        "not": ["register", "register"],
        "jump": ["symbol"],
        "sub": reg3,
        "or": reg3,
        "sar": reg3,
        "seq": reg3,
        "slt": reg3,
        "sltu": reg3,
        "remu": reg3,
        "rems": reg3,
        "beq": branch,
        "bne": branch,
        "blt": branch,
        "bge": branch,
        "bltu": branch,
        "bgeu": branch,
    }


# {"責務": "命令を作る(短い書き方)", "処理": ["Instructionを作る"], "引数": ["opcode: 命令名", "operands: オペランド"], "戻り値": ["Instruction"], "副作用": [], "エラー": []}
def _i(opcode: str, *operands) -> Instruction:
    return Instruction(opcode, tuple(operands))


# {"責務": "dest = a - b (基底: const -1, mul, add)", "処理": ["m1=-1", "neg=b*m1", "dest=a+neg"], "引数": ["dest", "a", "b", "tmp: 2本以上の一時"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _sub(dest, a, b, tmp):
    m1, neg = tmp[0], tmp[1]
    return [
        _i("const", m1, Immediate(-1)),
        _i("mul", neg, b, m1),
        _i("add", dest, a, neg),
    ]


# {"責務": "dest = a | b (基底: xor, and, add。a|b = (a^b)+(a&b))", "処理": ["x=a^b", "y=a&b", "dest=x+y"], "引数": ["dest", "a", "b", "tmp: 2本以上"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _or(dest, a, b, tmp):
    x, y = tmp[0], tmp[1]
    return [_i("xor", x, a, b), _i("and", y, a, b), _i("add", dest, x, y)]


# {"責務": "dest = ~a (基底: const -1, xor)", "処理": ["m1=-1", "dest=a^m1"], "引数": ["dest", "a", "tmp: 1本以上"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _not(dest, a, tmp):
    m1 = tmp[0]
    return [_i("const", m1, Immediate(-1)), _i("xor", dest, a, m1)]


# {"責務": "dest = (a <u b) (基底: 借りの式 ((~a&b) | (~(a^b)&(a-b))) >> 63)", "処理": ["na=~a&b", "x=~(a^b)&(a-b)", "p=na|x", "dest=p>>63"], "引数": ["dest", "a", "b", "tmp: 7本"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _sltu(dest, a, b, tmp):
    m1, na, x, sd, negb, p, q = tmp[:7]
    return [
        _i("const", m1, Immediate(-1)),
        _i("xor", na, a, m1),
        _i("and", na, na, b),
        _i("xor", x, a, b),
        _i("xor", x, x, m1),
        *_sub(sd, a, b, [m1, negb]),
        _i("and", x, x, sd),
        _i("xor", p, na, x),
        _i("and", q, na, x),
        _i("add", p, p, q),
        _i("const", m1, Immediate(63)),
        _i("shr", dest, p, m1),
    ]


# {"責務": "dest = (a <s b) (基底: 差 d=a-b の符号を、オーバーフローで補正する式 (d ^ ((a^b)&(d^a))) >> 63)", "処理": ["t1=a^b", "d=a-b", "t2=d^a", "u=t1&t2", "d=d^u", "dest=d>>63"], "引数": ["dest", "a", "b", "tmp: 5本以上"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _slt(dest, a, b, tmp):
    t1, d, m1, neg, u = tmp[:5]
    return [
        _i("xor", t1, a, b),
        *_sub(d, a, b, [m1, neg]),
        _i("xor", u, d, a),
        _i("and", u, t1, u),
        _i("xor", d, d, u),
        _i("const", m1, Immediate(63)),
        _i("shr", dest, d, m1),
    ]


# {"責務": "dest = (a == b) (基底: x=a^b の0判定。x|(-x)の最上位bitはx≠0の時だけ1)", "処理": ["x=a^b", "neg=-x", "y=x|neg", "t=y>>63", "dest=t^1"], "引数": ["dest", "a", "b", "tmp: 8本"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _seq(dest, a, b, tmp):
    x, m1, neg, y, p, q, c, one = tmp[:8]
    return [
        _i("xor", x, a, b),
        _i("const", m1, Immediate(-1)),
        _i("mul", neg, x, m1),
        _i("xor", p, x, neg),
        _i("and", q, x, neg),
        _i("add", y, p, q),
        _i("const", c, Immediate(63)),
        _i("shr", y, y, c),
        _i("const", one, Immediate(1)),
        _i("xor", dest, y, one),
    ]


# {"責務": "dest = (a >>s b) (基底: 論理右シフト s と、符号が1の時だけ立てる上位ビット fill の or)", "処理": ["m1=-1", "low=-1>>b", "fill=~low", "sign=a>>63", "fill=sign*fill", "s=a>>b", "dest=s|fill"], "引数": ["dest", "a", "b", "tmp: 8本"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _sar(dest, a, b, tmp):
    m1, low, fill, sign, c, s, p, q = tmp[:8]
    return [
        _i("const", m1, Immediate(-1)),
        _i("shr", low, m1, b),
        _i("xor", fill, low, m1),
        _i("const", c, Immediate(63)),
        _i("shr", sign, a, c),
        _i("mul", fill, sign, fill),
        _i("shr", s, a, b),
        _i("xor", p, s, fill),
        _i("and", q, s, fill),
        _i("add", dest, p, q),
    ]


# {"責務": "dest = a - (a/b)*b (商はdivu/divs、乗算、減算で作る)", "処理": ["q=a/b", "prod=q*b", "dest=a-prod"], "引数": ["dest", "a", "b", "div: divuかdivs", "tmp: 4本以上"], "戻り値": ["命令列"], "副作用": [], "エラー": []}
def _rem(dest, a, b, div, tmp):
    q, prod = tmp[0], tmp[1]
    return [_i(div, q, a, b), _i("mul", prod, q, b), *_sub(dest, a, prod, tmp[2:4])]


# {"責務": "1つの派生命令を基底の列へ展開する。基底の命令はそのまま返す", "処理": ["命令名で展開を選ぶ", "分岐は比較の結果を一時に作ってから分岐命令へ"], "引数": ["ins: 命令"], "戻り値": ["基底命令の列"], "副作用": [], "エラー": []}
def lower_instruction(ins: Instruction) -> list[Instruction]:
    op, ops = ins.opcode, ins.operands
    if op == "mov":
        return [_i("add", ops[0], ops[1], ZERO)]
    if op == "not":
        return _not(ops[0], ops[1], POOL)
    if op == "sub":
        return _sub(ops[0], ops[1], ops[2], POOL)
    if op == "or":
        return _or(ops[0], ops[1], ops[2], POOL)
    if op == "sltu":
        return _sltu(ops[0], ops[1], ops[2], POOL)
    if op == "slt":
        return _slt(ops[0], ops[1], ops[2], POOL)
    if op == "seq":
        return _seq(ops[0], ops[1], ops[2], POOL)
    if op == "sar":
        return _sar(ops[0], ops[1], ops[2], POOL)
    if op == "remu":
        return _rem(ops[0], ops[1], ops[2], "divu", POOL)
    if op == "rems":
        return _rem(ops[0], ops[1], ops[2], "divs", POOL)
    if op == "jump":
        return [_i("brz", ZERO, ops[0])]
    if op in ("beq", "bne"):
        x = POOL[7]
        return [
            *_sub(x, ops[0], ops[1], POOL[0:2]),
            _i("brz" if op == "beq" else "brnz", x, ops[2]),
        ]
    if op in ("blt", "bge"):
        x = POOL[7]
        return [
            *_slt(x, ops[0], ops[1], POOL[0:5]),
            _i("brnz" if op == "blt" else "brz", x, ops[2]),
        ]
    if op in ("bltu", "bgeu"):
        x = POOL[7]
        return [
            *_sltu(x, ops[0], ops[1], POOL[0:7]),
            _i("brnz" if op == "bltu" else "brz", x, ops[2]),
        ]
    return [ins]


# {"責務": "Programの派生命令を基底へ展開し、ラベルを新しい位置へ付け替える", "処理": ["命令ごとに展開し、元のindexから新しいindexを作る", "ラベルは新しいindexへ移す"], "引数": ["program: 派生命令を含みうるProgram"], "戻り値": ["基底命令だけのProgram"], "副作用": [], "エラー": []}
def lower_program(program: Program) -> Program:
    new_index: list[int] = []
    lowered: list[Instruction] = []
    for instruction in program.instructions:
        new_index.append(len(lowered))
        lowered.extend(lower_instruction(instruction))
    new_index.append(len(lowered))
    labels = {name: new_index[index] for name, index in program.labels.items()}
    return Program(lowered, labels, program.profile)
