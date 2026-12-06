"""Core v1 canonical textの厳格なparser(Full parserとは別実装)。

文法・診断コード・境界入力の扱いは doc/jp/設計/Core文法とprofile契約.md の3・4節。
命令ごとのoperand数・種別・範囲はregistryだけを参照する。
"""

from __future__ import annotations

import re

from .core_diagnostic import CoreDiagnostic
from .core_syntax_error import CoreSyntaxError
from .instruction_set import InstructionSet
from .core_names import canonical_names_for
from .derived import derived_operand_kinds
from .ir import Immediate, Instruction, Program, Register, Symbol

_REGISTER = re.compile(r"r(0|[1-9][0-9]*)")
_IMMEDIATE = re.compile(r"(-?)(?:0x([0-9a-fA-F]+)|([0-9]+))")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_OPCODE_TOKEN = re.compile(r"[^ \t,]+")
_IMMEDIATE_KINDS = {"immediate", "memory_offset", "trap_code", "helper_id"}
_MAX_REGISTER = 31
_MAX_HEX_DIGITS = 16
# これより長い10進はどの範囲にも入らない。int()の桁数上限に当たる前に弾く。
_MAX_DECIMAL_DIGITS = 20


# {"責務": "1行の解析を打ち切って診断にするための内部例外", "フィールド": ["code: 診断コード", "message: 説明文", "column: 1始まりの位置"]}
class _LineError(Exception):
    # {"責務": "診断の内容を保持する", "処理": ["引数を保持する"], "引数": ["code: 診断コード", "message: 説明文", "column: 1始まりの位置"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, code: str, message: str, column: int) -> None:
        super().__init__(message)
        self.code, self.message, self.column = code, message, column


# {"責務": "Core v1 canonical textを解析してv1印つきのProgramを作る", "フィールド": ["max_diagnostics: 返す診断の上限", "_definitions: mnemonicからCore v1定義への辞書"]}
class CoreParser:
    DIAGNOSTIC_CODES = frozenset(
        {
            "core.syntax.unknown_opcode",
            "core.syntax.operand_count",
            "core.syntax.operand_kind",
            "core.syntax.separator",
            "core.syntax.register_range",
            "core.syntax.immediate_range",
            "core.syntax.label_duplicate",
            "core.syntax.label_undefined",
            "core.syntax.label_reserved",
            "core.syntax.line_form",
            "core.syntax.encoding",
            "core.profile.disallowed",
        }
    )

    # {"責務": "診断上限を設定し命令定義を読み込む", "処理": ["上限を検査する", "registryのCore v1定義を取得する"], "引数": ["max_diagnostics: 1以上の整数"], "戻り値": [], "副作用": [], "エラー": ["上限が不正ならValueError"]}
    def __init__(
        self,
        max_diagnostics: int = 20,
        *,
        derived: bool = False,
        spelling: str = "short",
    ) -> None:
        if type(max_diagnostics) is not int or max_diagnostics < 1:
            raise ValueError("max_diagnostics must be a positive integer")
        self.max_diagnostics = max_diagnostics
        # 表記: fullはフルネームだけを受け、正規名へ直して格納する(assam/core_names.py, PRO-40)
        self._canonical = canonical_names_for(spelling)
        if spelling == "full" and derived:
            raise ValueError("the full spelling cannot be combined with derived names")
        self._definitions = InstructionSet().core_v1_definitions()
        if spelling == "full":
            self._definitions = {
                full: self._definitions[short]
                for full, short in self._canonical.items()
            }
        if derived:
            # アセンブラ層: 派生命令の名前も受け付ける(展開はassam.derivedが行う。Core文法は変えない)
            for name, kinds in derived_operand_kinds().items():
                self._definitions[name] = {
                    "operands": [{"kind": kind} for kind in kinds]
                }

    # {"責務": "source全体を解析する", "処理": ["LFで行に分ける", "各行をlabel定義か命令として解析し診断を集める", "label参照と末尾labelを2巡目で検査する", "診断があれば位置順に上限件数まで送出する"], "引数": ["source: str またはUTF-8のbytes"], "戻り値": ["v1印つきのProgram"], "副作用": [], "エラー": ["不正なsourceはCoreSyntaxError"]}
    def parse(self, source: str | bytes) -> Program:
        newline = b"\n" if isinstance(source, bytes) else "\n"
        pieces = source.split(newline)
        instructions: list[Instruction] = []
        labels: dict[str, int] = {}
        label_sites: list[tuple[str, int, str, int]] = []
        references: list[tuple[str, int, str, int]] = []
        diagnostics: list[CoreDiagnostic] = []
        # 命令行の数。誤りのある行も数え、後続のlabelを末尾labelと誤診しない。
        slots = 0
        for number, piece in enumerate(pieces, 1):
            terminated = number < len(pieces)
            text = ""
            is_label = False
            try:
                text = self._decode(piece, terminated)
                code = self._code_part(text, number)
                stripped = code.strip(" \t")
                if not stripped:
                    continue
                column = len(code) - len(code.lstrip(" \t")) + 1
                if ":" in stripped:
                    is_label = True
                    name = self._label_name(stripped, column)
                    if name in labels:
                        raise _LineError(
                            "core.syntax.label_duplicate",
                            f"label {name!r} is already defined",
                            column,
                        )
                    labels[name] = slots
                    label_sites.append((name, number, text, column))
                    continue
                instruction, targets = self._instruction(code, number)
                instructions.append(instruction)
                references.extend(
                    (name, number, text, position) for name, position in targets
                )
            except _LineError as error:
                if isinstance(piece, bytes):
                    text = piece.removesuffix(b"\r").decode("utf-8", "replace")
                else:
                    text = piece.removesuffix("\r")
                diagnostics.append(
                    CoreDiagnostic(
                        error.code, error.message, number, error.column, text
                    )
                )
            if not is_label:
                slots += 1
        for name, number, text, column in references:
            if name not in labels:
                diagnostics.append(
                    CoreDiagnostic(
                        "core.syntax.label_undefined",
                        f"label {name!r} is not defined",
                        number,
                        column,
                        text,
                    )
                )
        for name, number, text, column in label_sites:
            if labels[name] >= slots:
                diagnostics.append(
                    CoreDiagnostic(
                        "core.syntax.line_form",
                        f"label {name!r} has no instruction after it",
                        number,
                        column,
                        text,
                    )
                )
        if diagnostics:
            diagnostics.sort(key=lambda d: (d.line, d.column))
            raise CoreSyntaxError(diagnostics[: self.max_diagnostics])
        return Program(instructions, labels, InstructionSet.core_v1_profile_marker())

    # {"責務": "1行を文字列にして行末のCRを除く", "処理": ["改行で終わる行の末尾CRを1つ除く", "bytesはUTF-8として復号する", "BOMと制御文字とsurrogateを拒否する"], "引数": ["piece: LFで分けた1行", "terminated: 後ろにLFがあったか"], "戻り値": ["行の文字列"], "副作用": [], "エラー": ["encoding違反は_LineError"]}
    @staticmethod
    def _decode(piece: str | bytes, terminated: bool) -> str:
        if isinstance(piece, bytes):
            try:
                text = piece.decode("utf-8")
            except UnicodeDecodeError as exc:
                column = len(piece[: exc.start].decode("utf-8")) + 1
                raise _LineError(
                    "core.syntax.encoding", "source is not valid UTF-8", column
                ) from exc
        else:
            text = piece
        if terminated:
            text = text.removesuffix("\r")
        for column, char in enumerate(text, 1):
            value = ord(char)
            if (
                (value < 0x20 and char != "\t")
                or 0x7F <= value <= 0x9F
                or 0xD800 <= value <= 0xDFFF
            ):
                raise _LineError(
                    "core.syntax.encoding",
                    f"control or invalid character U+{value:04X}",
                    column,
                )
        return text

    # {"責務": "コメントを除いたcode部分を取り出す", "処理": ["先頭のBOMを拒否する", "コメントより前の引用符を拒否する", "コメント外の非ASCIIを拒否する"], "引数": ["text: 復号済みの行", "number: 行番号"], "戻り値": ["コメントを除いた文字列"], "副作用": [], "エラー": ["違反は_LineError"]}
    @staticmethod
    def _code_part(text: str, number: int) -> str:
        if number == 1 and text.startswith("﻿"):
            raise _LineError(
                "core.syntax.encoding", "byte order mark is not allowed", 1
            )
        code = text.split(";", 1)[0]
        quote = code.find('"')
        if quote >= 0:
            raise _LineError(
                "core.profile.disallowed",
                "string operands are a Full feature",
                quote + 1,
            )
        for column, char in enumerate(code, 1):
            if not char.isascii():
                raise _LineError(
                    "core.syntax.encoding",
                    "non-ASCII is allowed only in comments",
                    column,
                )
        return code

    # {"責務": "label定義行からlabel名を取り出す", "処理": ["ident直後のコロンだけの行か検査する", "予約語との衝突を拒否する"], "引数": ["stripped: 前後の空白を除いた行", "column: 行内の開始位置"], "戻り値": ["label名"], "副作用": [], "エラー": ["違反は_LineError"]}
    def _label_name(self, stripped: str, column: int) -> str:
        name = stripped[:-1]
        if not stripped.endswith(":") or _IDENT.fullmatch(name) is None:
            raise _LineError(
                "core.syntax.line_form",
                "a label definition is 'name:' on its own line",
                column,
            )
        if _REGISTER.fullmatch(name) or name in self._definitions:
            raise _LineError(
                "core.syntax.label_reserved", f"label {name!r} is reserved", column
            )
        return name

    # {"責務": "命令行を解析する", "処理": ["opcodeを定義表から引く", "カンマ区切りを検査する", "operand数と各operandを定義に照らす"], "引数": ["code: コメントを除いた行", "number: 行番号"], "戻り値": ["Instructionと(参照label名, 列)の一覧の組"], "副作用": [], "エラー": ["違反は_LineError"]}
    def _instruction(
        self, code: str, number: int
    ) -> tuple[Instruction, list[tuple[str, int]]]:
        stripped = code.lstrip(" \t")
        if stripped.startswith(","):
            raise _LineError(
                "core.syntax.separator", "unexpected comma", code.index(",") + 1
            )
        match = _OPCODE_TOKEN.search(code)
        column = match.start() + 1
        opcode = match.group()
        definition = self._definitions.get(opcode)
        if definition is None:
            raise _LineError(
                "core.syntax.unknown_opcode",
                f"{opcode!r} is not a Core v1 opcode",
                column,
            )
        tokens = self._split_operands(code, match.end())
        expected = definition["operands"]
        if len(tokens) != len(expected):
            raise _LineError(
                "core.syntax.operand_count",
                f"{opcode} takes {len(expected)} operand(s), got {len(tokens)}",
                column,
            )
        operands, targets = [], []
        for spec, (token, position) in zip(expected, tokens):
            operand = self._operand(spec, token, position)
            operands.append(operand)
            if isinstance(operand, Symbol):
                targets.append((operand.name, position))
        return (
            Instruction(self._canonical.get(opcode, opcode), tuple(operands), number),
            targets,
        )

    # {"責務": "opcodeより後ろをカンマでoperandに分ける", "処理": ["カンマで分割する", "空の区画と空白区切りを拒否する"], "引数": ["code: コメントを除いた行", "start: opcodeの終わりの位置"], "戻り値": ["(token, 列)の一覧"], "副作用": [], "エラー": ["区切り違反は_LineError"]}
    @staticmethod
    def _split_operands(code: str, start: int) -> list[tuple[str, int]]:
        if not code[start:].strip(" \t"):
            return []
        tokens = []
        offset = start
        parts = code[start:].split(",")
        for index, part in enumerate(parts):
            token = part.strip(" \t")
            leading = len(part) - len(part.lstrip(" \t"))
            if not token:
                # 空の区画は後ろのカンマを指し、末尾の区画は直前のカンマを指す
                last = index == len(parts) - 1
                column = offset if last else offset + len(part) + 1
                raise _LineError(
                    "core.syntax.separator", "missing operand next to a comma", column
                )
            if " " in token or "\t" in token:
                raise _LineError(
                    "core.syntax.separator",
                    "operands must be separated by commas",
                    offset + leading + 1,
                )
            tokens.append((token, offset + leading + 1))
            offset += len(part) + 1
        return tokens

    # {"責務": "1つのoperand tokenを定義の種別と範囲で型付けする", "処理": ["r31を超えるレジスタ表記はどの位置でも範囲違反にする", "レジスタ位置はr0からr31を要求する", "即値系はregistryのminとmaxで検査する", "symbol位置はidentを要求する"], "引数": ["spec: registryのoperand定義", "token: operandの文字列", "column: 1始まりの位置"], "戻り値": ["Register, Immediate, Symbolのいずれか"], "副作用": [], "エラー": ["種別・範囲違反は_LineError"]}
    @staticmethod
    def _operand(spec: dict, token: str, column: int):
        kind = spec["kind"]
        register = _REGISTER.fullmatch(token)
        if register:
            digits = register.group(1)
            # 範囲外のレジスタ表記は、置かれた位置の種別にかかわらず範囲違反にする(PRO-19)
            if len(digits) > 2 or int(digits) > _MAX_REGISTER:
                raise _LineError(
                    "core.syntax.register_range", "registers are r0 to r31", column
                )
            if kind == "register":
                return Register(int(digits))
        if kind in _IMMEDIATE_KINDS:
            number = _IMMEDIATE.fullmatch(token)
            if number:
                sign, hexadecimal, decimal = number.groups()
                if hexadecimal is not None:
                    fits = len(hexadecimal) <= _MAX_HEX_DIGITS
                    value = int(hexadecimal, 16) if fits else 0
                else:
                    digits = decimal.lstrip("0") or "0"
                    fits = len(digits) <= _MAX_DECIMAL_DIGITS
                    value = int(digits) if fits else 0
                if sign:
                    value = -value
                if not fits or not int(spec["min"]) <= value <= int(spec["max"]):
                    raise _LineError(
                        "core.syntax.immediate_range",
                        f"immediate must be in [{spec['min']}, {spec['max']}]",
                        column,
                    )
                return Immediate(value)
        if kind == "symbol" and register is None and _IDENT.fullmatch(token):
            return Symbol(token)
        raise _LineError(
            "core.syntax.operand_kind", f"expected {kind}, got {token!r}", column
        )
