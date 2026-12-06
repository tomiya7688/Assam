"""Core v1の独立した参照実行器(差分検査の基準)。

assam/core_vm.py とは別の実装で、テキストを直接読み、整数の剰余演算だけで意味を再現する。
同じ結果になることを見ることで、CoreVMの実装誤りを検出する。trapは種別(kind)だけを比べる。
"""

import hashlib
import re

MOD = 1 << 64
ALU_OPS = {"add", "mul", "mulhu", "mulhs", "divu", "divs", "and", "xor", "shl", "shr"}
LOADS = {
    "ld8u": (1, False),
    "ld16u": (2, False),
    "ld32u": (4, False),
    "ld64": (8, False),
    "ld8s": (1, True),
    "ld16s": (2, True),
    "ld32s": (4, True),
}
STORES = {"st8": 1, "st16": 2, "st32": 4, "st64": 8}
LABEL = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):$")


class OracleTrap(Exception):
    # {"責務": "参照実行器のtrapを運ぶ", "フィールド": ["kind: trap種別"], "副作用": [], "エラー": []}
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


# {"責務": "テキストを命令の列と、label→命令indexの表にする", "処理": ["行を読む", "labelは次の命令のindexとして記録", "命令は名前と引数の文字列に分ける"], "引数": ["text: Core v1 text"], "戻り値": ["(命令の列, labelの辞書)"], "副作用": [], "エラー": []}
def parse(text):
    instructions, labels = [], {}
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        match = LABEL.match(line)
        if match:
            labels[match.group(1)] = len(instructions)
            continue
        name, _, rest = line.partition(" ")
        args = [a.strip() for a in rest.split(",")] if rest else []
        instructions.append((name, args))
    return instructions, labels


# {"責務": "レジスタ・即値のオペランドを値にする(即値は2^64の剰余)", "処理": ["rNならレジスタ値", "それ以外は整数としてmod 2^64"], "引数": ["regs: レジスタ", "token: 文字列"], "戻り値": ["0〜2^64-1の整数"], "副作用": [], "エラー": []}
def _val(regs, token):
    if re.fullmatch(r"r\d+", token):
        return regs[int(token[1:])]
    return int(token) % MOD


# {"責務": "符号つき64bitに直す", "処理": ["2の補数として解釈"], "引数": ["v: 0〜2^64-1"], "戻り値": ["符号つき整数"], "副作用": [], "エラー": []}
def _s64(v):
    return v - MOD if v >= MOD >> 1 else v


# {"責務": "参照実行器でプログラムを実行し、status・レジスタ・メモリのSHA-256・trap種別を返す", "処理": ["命令を1つずつ実行する", "trapや停止で終える", "上限に達すればlimit"], "引数": ["text: Core v1 text", "memory_bytes: メモリ量", "max_steps: 上限"], "戻り値": ["{status, registers, memory_sha256, trap_kind}"], "副作用": [], "エラー": []}
def run(text, *, memory_bytes=4096, max_steps=100000):
    instructions, labels = parse(text)
    regs = [0] * 32
    mem = bytearray(memory_bytes)
    pc = 0
    status, trap_kind = "limit", None
    try:
        for _ in range(max_steps):
            name, args = instructions[pc]
            nxt = pc + 1
            if name == "halt":
                status = "halted"
                break
            if name == "const":
                _put(regs, args[0], _val(regs, args[1]))
            elif name in ALU_OPS:
                _put(
                    regs, args[0], _alu(name, _val(regs, args[1]), _val(regs, args[2]))
                )
            elif name in LOADS:
                width, signed = LOADS[name]
                ea = (_val(regs, args[1]) + int(args[2])) % MOD
                _check(ea, width, memory_bytes)
                value = int.from_bytes(mem[ea : ea + width], "little")
                if signed and value >= 1 << (8 * width - 1):
                    value -= 1 << (8 * width)
                _put(regs, args[0], value % MOD)
            elif name in STORES:
                width = STORES[name]
                ea = (_val(regs, args[1]) + int(args[2])) % MOD
                _check(ea, width, memory_bytes)
                data = (_val(regs, args[0]) & ((1 << (8 * width)) - 1)).to_bytes(
                    width, "little"
                )
                mem[ea : ea + width] = data
            elif name == "brz":
                if _val(regs, args[0]) == 0:
                    nxt = labels[args[1]]
            elif name == "brnz":
                if _val(regs, args[0]) != 0:
                    nxt = labels[args[1]]
            elif name == "jal":
                _put(regs, args[0], pc + 1)
                nxt = labels[args[1]]
            elif name == "jr":
                nxt = _val(regs, args[0])
                if nxt >= len(instructions):
                    raise OracleTrap("invalid_jump_target")
            elif name == "trap":
                raise OracleTrap("explicit")
            elif name == "hcall":
                raise OracleTrap("unknown_helper")
            else:
                raise AssertionError(f"oracle has no rule for {name}")
            if nxt >= len(instructions):
                raise OracleTrap("invalid_jump_target")
            pc = nxt
    except OracleTrap as exc:
        status, trap_kind = "trapped", exc.kind
    return {
        "status": status,
        "registers": [str(r) for r in regs],
        "memory_sha256": hashlib.sha256(bytes(mem)).hexdigest(),
        "trap_kind": trap_kind,
    }


# {"責務": "書き込み先に値を書く(r0は捨てる)", "処理": ["r0なら何もしない", "それ以外はmod 2^64で書く"], "引数": ["regs: レジスタ", "token: 書き込み先", "value: 値"], "戻り値": [], "副作用": ["regsを書き換える"], "エラー": []}
def _put(regs, token, value):
    index = int(token[1:])
    if index != 0:
        regs[index] = value % MOD


# {"責務": "メモリ範囲を検査する", "処理": ["終端が範囲内か調べる"], "引数": ["ea: 先頭", "width: 幅", "size: メモリ量"], "戻り値": [], "副作用": [], "エラー": ["範囲外ならOracleTrap"]}
def _check(ea, width, size):
    if ea + width > size:
        raise OracleTrap("memory_out_of_range")


# {"責務": "2項演算の結果を作る(0除数はtrap)", "処理": ["演算ごとに式を当てる", "除算は0方向へ丸める"], "引数": ["name: 命令名", "a: 値1", "b: 値2"], "戻り値": ["0〜2^64-1の結果"], "副作用": [], "エラー": ["除数0ならOracleTrap"]}
def _alu(name, a, b):
    if name in ("divu", "divs") and b == 0:
        raise OracleTrap("div_by_zero")
    if name == "add":
        return (a + b) % MOD
    if name == "mul":
        return (a * b) % MOD
    if name == "mulhu":
        return (a * b >> 64) % MOD
    if name == "mulhs":
        return (_s64(a) * _s64(b) >> 64) % MOD
    if name == "divu":
        return a // b
    if name == "divs":
        q = abs(_s64(a)) // abs(_s64(b))
        return (q if (_s64(a) < 0) == (_s64(b) < 0) else -q) % MOD
    if name == "and":
        return a & b
    if name == "xor":
        return a ^ b
    if name == "shl":
        return (a << (b & 63)) % MOD
    if name == "shr":
        return a >> (b & 63)
    raise AssertionError(name)
