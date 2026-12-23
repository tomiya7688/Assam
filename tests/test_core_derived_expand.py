"""派生命令の展開（assam/core_derived_expand.py の expand_derived と assam core expand）のテスト。"""

import pytest

from assam.cli import main
from assam.core_derived_expand import expand_derived
from assam.core_parser import CoreParser


# {"責務": "展開結果の行を基底だけのCore v1として解析できるか確かめる", "処理": ["行を1つのtextにする", "派生を許さないCoreParserで解析する"], "引数": ["lines: 展開結果の行"], "戻り値": ["解析できればProgram"], "副作用": [], "エラー": ["派生名や基底外の命令が含まれればCoreSyntaxError"]}
def _parse_base(lines):
    return CoreParser().parse("".join(f"    {line}\n" for line in lines))


def test_expand_known_name_gives_only_base_instructions():
    lines = expand_derived("sub")
    assert lines == ["const r24, -1", "mul r25, r3, r24", "add r1, r2, r25"]
    program = _parse_base(lines)
    assert [ins.opcode for ins in program.instructions] == ["const", "mul", "add"]


def test_expand_unknown_name_raises_value_error():
    with pytest.raises(ValueError):
        expand_derived("nosuch")


def test_cli_expand_known_name_exits_zero(capsys):
    assert main(["core", "expand", "sub"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["const r24, -1", "mul r25, r3, r24", "add r1, r2, r25"]


def test_cli_expand_unknown_name_exits_one(capsys):
    assert main(["core", "expand", "nosuch"]) == 1
    assert "nosuch" in capsys.readouterr().err
