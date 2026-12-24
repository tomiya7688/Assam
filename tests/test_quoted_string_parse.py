"""Issue #10: 引用文字列の中の ; # 数値 レジスタ名が、コメントや別operandに変わらないことを確かめる。

# {"責務": "引用文字列の内容が字句解析でデータとして保存されることを検証する", "対象": ["assam.parser.parse", "assam.parser.parse_program"], "補足": ["Full ASSAMのテキスト入力のみを対象にする", "Core profileの文字列拒否は別テストが担当する"]}
"""

from assam import VM, parse_program
from assam.ir import Register, StringLiteral


def _operands(source):
    # {"責務": "1命令目のoperand列を取り出す", "処理": ["parse_programで解析する", "1命令目のoperandを返す"], "引数": ["source: 1命令のFull ASSAM原文"], "戻り値": ["operandの tuple"], "副作用": [], "エラー": []}
    return parse_program(source).instructions[0].operands


def test_semicolon_inside_quotes_is_data_not_comment():
    # 引用符内の ; はコメントにならず、文字列の一部として保存される
    operands = _operands('Move r0 "a;b"\nHalt')
    assert operands == (Register(0), StringLiteral("a;b"))


def test_hash_inside_quotes_is_data_not_comment():
    # 引用符内の # もコメントにならず、後ろの ; のコメントは除かれる
    operands = _operands('Move r0 "a#b" ; comment\nHalt')
    assert operands == (Register(0), StringLiteral("a#b"))


def test_numeric_looking_string_stays_string():
    # 数値に見える文字列は即値に変換されず、文字列のまま保存される
    operands = _operands('Move r0 "123"\nHalt')
    assert operands == (Register(0), StringLiteral("123"))


def test_register_looking_string_stays_string():
    # レジスタ名に見える文字列はレジスタに変換されず、文字列のまま保存される
    operands = _operands('Move r0 "r1"\nHalt')
    assert operands == (Register(0), StringLiteral("r1"))


def test_empty_string_is_one_operand():
    # 空の引用文字列も1つのoperandとして保存される
    operands = _operands('Move r0 ""\nHalt')
    assert operands == (Register(0), StringLiteral(""))


def test_comma_and_spaces_inside_quotes_do_not_split_operands():
    # 引用符内のカンマと空白は区切りにならず、1つの文字列operandになる
    operands = _operands('Move r0 "x, y  z"\nHalt')
    assert operands == (Register(0), StringLiteral("x, y  z"))


def test_quoted_values_reach_vm_as_text():
    # VMに渡った引用文字列は、数値やレジスタ参照に化けずにそのまま値になる
    vm = VM(parse_program('Move r0 "r1"\nHalt'))
    assert vm.run()["r0"] == "r1"
