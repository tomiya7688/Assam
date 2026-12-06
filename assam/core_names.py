"""Core v1 のフルネーム表記（表層の別名）。

正規の短い命令名（例: add）と1対1に対応する英語の名前（例: addition）を定める。
別名は文字の綴りだけを変え、命令の意味・オペランド・機械表現（registry）は変えない。
パーサーは別名を正規名へ直してから検査するので、Program以降（VM・翻訳・conformance）は同じ。
"""

# 正規名 -> フルネーム。Core v1の29命令と1対1（検査は tests/test_core_names.py）
FULL_NAMES = {
    "const": "constant",
    "add": "addition",
    "mul": "multiplication",
    "mulhu": "multiplication_high_unsigned",
    "mulhs": "multiplication_high_signed",
    "divu": "division_unsigned",
    "divs": "division_signed",
    "and": "bitwise_and",
    "xor": "bitwise_xor",
    "shl": "shift_left",
    "shr": "shift_right",
    "ld8u": "load_unsigned_8",
    "ld8s": "load_signed_8",
    "ld16u": "load_unsigned_16",
    "ld16s": "load_signed_16",
    "ld32u": "load_unsigned_32",
    "ld32s": "load_signed_32",
    "ld64": "load_64",
    "st8": "store_8",
    "st16": "store_16",
    "st32": "store_32",
    "st64": "store_64",
    "brz": "branch_if_zero",
    "brnz": "branch_if_nonzero",
    "jal": "jump_and_link",
    "jr": "jump_register",
    "halt": "halt",
    "trap": "trap",
    "hcall": "host_call",
}

# フルネーム -> 正規名
SHORT_NAMES = {full: short for short, full in FULL_NAMES.items()}

# 表記の種類。short は従来の正規名、full はフルネーム
SPELLINGS = ("short", "full")


# {"責務": "表記の種類を検査し、正規名への対応表を返す", "処理": ["表記の種類を確かめる", "fullならフルネーム→正規名の表を返す", "shortなら空の表を返す"], "引数": ["spelling: 表記の種類"], "戻り値": ["フルネーム→正規名の表(shortは空)"], "副作用": [], "エラー": ["未知の表記でValueError"]}
def canonical_names_for(spelling: str) -> dict:
    if spelling not in SPELLINGS:
        raise ValueError(f"spelling must be one of {SPELLINGS}")
    return dict(SHORT_NAMES) if spelling == "full" else {}
