"""Translate a deliberately small, documented subset of C into ASSAM."""

from __future__ import annotations

import re

from .core_emitter import CoreEmitter
from .core_program_check import CoreProgramValidator
from .instruction_set import InstructionSet
from .ir import Instruction, Program


class CTranslator:
    """Translate simple integer-only C ``main`` functions into Assam Core v1.

    The result is in ``r1`` when ``main`` returns, followed by ``halt``
    (C frontend convention, not part of Core semantics). ``r0`` is the
    constant zero in v1 and is never used as a result register.
    """

    _main = re.compile(r"\bint\s+main\s*\(\s*(?:void)?\s*\)\s*\{")
    _identifier = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
    _token = re.compile(
        r"\s*(0[xX][0-9A-Fa-f]+|[0-9]+|[A-Za-z_][A-Za-z0-9_]*|[()+\-*/%])"
    )
    _precedence = {"+": 10, "-": 10, "*": 20, "/": 20, "%": 20}
    _opcodes = {"+": "add", "*": "mul", "/": "divs"}
    _result_register = "r1"

    def __init__(self) -> None:
        self._variables: dict[str, str] = {}
        self._temporaries: set[str] = set()
        self._instructions: list[Instruction] = []
        self._instruction_set = InstructionSet()

    def translate(self, source: str) -> Program:
        """Translate one ``int main()`` function or raise ValueError."""
        self._variables = {}
        self._temporaries = set()
        self._instructions = []
        clean_source = re.sub(r"/\*.*?\*/|//[^\r\n]*", "", source, flags=re.S)
        body = self._main_body(clean_source)
        statements = [item.strip() for item in body.split(";") if item.strip()]
        if not statements:
            raise ValueError("C main must contain a return statement")

        has_return = False
        for index, statement in enumerate(statements):
            if statement.startswith("return") and (
                len(statement) == 6 or statement[6].isspace()
            ):
                if index != len(statements) - 1:
                    raise ValueError(
                        "return must be the final statement in the supported C subset"
                    )
                expression = self._parse_expression(statement[6:].strip())
                value, temporary = self._compile_expression(expression)
                self._emit_value(self._result_register, value)
                self._release_temporary(value, temporary)
                self._instructions.append(Instruction("halt"))
                has_return = True
                continue
            if has_return:
                raise ValueError("statements after return are not supported")
            self._translate_statement(statement)

        if not has_return:
            raise ValueError("C main must end with a return statement")
        program = Program(
            self._instructions, {}, InstructionSet.core_v1_profile_marker()
        )
        CoreProgramValidator().check(program)
        return program

    def to_source(self, program: Program) -> str:
        """Format the translated program as canonical Core v1 text."""
        return CoreEmitter().emit(program)

    def _main_body(self, source: str) -> str:
        match = self._main.search(source)
        if match is None:
            raise ValueError("expected an 'int main()' or 'int main(void)' function")
        depth = 1
        for index in range(match.end(), len(source)):
            if source[index] == "{":
                depth += 1
            elif source[index] == "}":
                depth -= 1
                if depth == 0:
                    if source[index + 1 :].strip():
                        raise ValueError("only one C main function is supported")
                    return source[match.end() : index]
        raise ValueError("C main function is missing a closing brace")

    def _translate_statement(self, statement: str) -> None:
        declaration = re.fullmatch(
            r"int\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*=\s*(.+))?", statement, re.S
        )
        if declaration:
            name, source_expression = declaration.groups()
            if name in self._variables:
                raise ValueError(f"duplicate C variable: {name}")
            register = self._allocate_variable(name)
            if source_expression is None:
                self._instructions.append(Instruction("const", (register, 0)))
            else:
                value, temporary = self._compile_expression(
                    self._parse_expression(source_expression)
                )
                self._emit_value(register, value)
                self._release_temporary(value, temporary)
            return

        assignment = re.fullmatch(
            r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)", statement, re.S
        )
        if assignment:
            name, source_expression = assignment.groups()
            if name not in self._variables:
                raise ValueError(f"assignment to undeclared C variable: {name}")
            value, temporary = self._compile_expression(
                self._parse_expression(source_expression)
            )
            self._emit_value(self._variables[name], value)
            self._release_temporary(value, temporary)
            return

        raise ValueError(f"unsupported C statement: {statement}")

    def _parse_expression(self, expression: str):
        tokens = self._tokenize(expression)
        self._tokens = tokens
        self._token_index = 0
        node = self._parse_binary(0)
        if self._token_index != len(self._tokens):
            raise ValueError(
                f"unexpected token in C expression: {self._tokens[self._token_index]!r}"
            )
        return node

    def _tokenize(self, expression: str) -> list[str]:
        tokens = []
        position = 0
        while position < len(expression):
            if not expression[position:].strip():
                break
            match = self._token.match(expression, position)
            if match is None:
                raise ValueError(
                    f"unsupported character in C expression at offset {position}"
                )
            tokens.append(match.group(1))
            position = match.end()
        if not tokens:
            raise ValueError("empty C expression")
        return tokens

    def _parse_binary(self, minimum_precedence: int):
        left = self._parse_primary()
        while self._token_index < len(self._tokens):
            operator = self._tokens[self._token_index]
            precedence = self._precedence.get(operator, -1)
            if precedence < minimum_precedence:
                break
            self._token_index += 1
            right = self._parse_binary(precedence + 1)
            left = (operator, left, right)
        return left

    def _parse_primary(self):
        if self._token_index >= len(self._tokens):
            raise ValueError("expected an operand in C expression")
        token = self._tokens[self._token_index]
        self._token_index += 1
        if token == "-":
            return ("negate", self._parse_primary())
        if token == "+":
            return self._parse_primary()
        if token == "(":
            expression = self._parse_binary(0)
            if (
                self._token_index >= len(self._tokens)
                or self._tokens[self._token_index] != ")"
            ):
                raise ValueError("unclosed parenthesis in C expression")
            self._token_index += 1
            return expression
        if token == ")" or token in self._precedence:
            raise ValueError(f"expected an operand, got {token!r}")
        if token[0].isdigit():
            return int(token, 16 if token.lower().startswith("0x") else 10)
        if self._identifier.fullmatch(token):
            if token not in self._variables:
                raise ValueError(f"use of undeclared C variable: {token}")
            return token
        raise ValueError(f"unsupported C expression token: {token!r}")

    def _compile_expression(self, node) -> tuple[int | str, bool]:
        if isinstance(node, int):
            return node, False
        if isinstance(node, str):
            return self._variables[node], False
        if node[0] == "negate":
            value, temporary = self._compile_expression(node[1])
            value, temporary = self._materialize(value, temporary)
            destination = self._allocate_temporary()
            self._emit_negate(destination, value)
            self._release_temporary(value, temporary)
            return destination, True

        operator, left_node, right_node = node
        left, left_temporary = self._compile_expression(left_node)
        left, left_temporary = self._materialize(left, left_temporary)
        right, right_temporary = self._compile_expression(right_node)
        right, right_temporary = self._materialize(right, right_temporary)
        destination = self._allocate_temporary()
        if operator == "-":
            # Core v1に減算命令は無い(PRO-27): right*(-1)を作り、leftと加算する
            self._emit_subtract(destination, left, right)
        elif operator == "%":
            # 剰余は基底だけで書く: q=left/right(divs)、dest=left-q*right
            quotient = self._allocate_temporary()
            self._instructions.append(Instruction("divs", (quotient, left, right)))
            product = self._allocate_temporary()
            self._instructions.append(Instruction("mul", (product, quotient, right)))
            self._emit_subtract(destination, left, product)
            self._temporaries.discard(quotient)
            self._temporaries.discard(product)
        else:
            self._instructions.append(
                Instruction(self._opcodes[operator], (destination, left, right))
            )
        self._release_temporary(left, left_temporary)
        self._release_temporary(right, right_temporary)
        return destination, True

    # {"責務": "値を指定レジスタへ入れる(即値はconst、レジスタはmov)", "処理": ["即値ならconst", "同じレジスタならmovを省く", "違えばmov"], "引数": ["register: 書き込み先レジスタ名", "value: 即値またはレジスタ名"], "戻り値": [], "副作用": ["命令列へ追加する"], "エラー": []}
    def _emit_value(self, register: str, value) -> None:
        if isinstance(value, int):
            self._instructions.append(Instruction("const", (register, value)))
        elif value != register:
            self._instructions.append(Instruction("add", (register, value, "r0")))

    # {"責務": "dest = -value を、-1との乗算で作る(Core v1に減算・否定命令は無い: PRO-27)", "処理": ["-1を一時レジスタへconst", "value*(-1)をmul"], "引数": ["destination: 書き込み先レジスタ", "value: レジスタ名"], "戻り値": [], "副作用": ["一時レジスタを使い命令を追加する"], "エラー": ["一時レジスタ不足でValueError"]}
    def _emit_negate(self, destination: str, value: str) -> None:
        minus_one = self._allocate_temporary()
        self._instructions.append(Instruction("const", (minus_one, -1)))
        self._instructions.append(Instruction("mul", (destination, value, minus_one)))
        self._temporaries.discard(minus_one)

    # {"責務": "dest = left - right を、right*(-1)とleftの加算で作る(PRO-27)", "処理": ["right*(-1)を一時へ作る", "leftと加算する"], "引数": ["destination: 書き込み先", "left: 左辺レジスタ", "right: 右辺レジスタ"], "戻り値": [], "副作用": ["一時レジスタを使い命令を追加する"], "エラー": ["一時レジスタ不足でValueError"]}
    def _emit_subtract(self, destination: str, left: str, right: str) -> None:
        negated = self._allocate_temporary()
        self._emit_negate(negated, right)
        self._instructions.append(Instruction("add", (destination, left, negated)))
        self._temporaries.discard(negated)

    # {"責務": "即値をレジスタへ読み込み、レジスタ値はそのまま返す", "処理": ["即値なら一時レジスタへconst", "レジスタならそのまま"], "引数": ["value: 即値またはレジスタ名", "is_temporary: 一時レジスタか"], "戻り値": ["(レジスタ名, 一時レジスタか)"], "副作用": ["即値の場合は命令と一時レジスタを追加する"], "エラー": ["一時レジスタが足りない場合はValueError"]}
    def _materialize(self, value, is_temporary: bool):
        if not isinstance(value, int):
            return value, is_temporary
        destination = self._allocate_temporary()
        self._instructions.append(Instruction("const", (destination, value)))
        return destination, True

    # {"責務": "値をレジスタ名として返す(即値はr0扱いにしない)", "処理": ["即値は一時レジスタへ読み込む"], "引数": ["value: 即値またはレジスタ名"], "戻り値": ["レジスタ名"], "副作用": ["即値の場合は命令を追加する"], "エラー": []}
    def _as_register(self, value) -> str:
        materialized, _ = self._materialize(value, False)
        return materialized

    def _allocate_variable(self, name: str) -> str:
        for index in range(1, 16):
            register = f"r{index}"
            if register not in self._variables.values():
                self._variables[name] = register
                return register
        raise ValueError("C subset supports at most 15 local integer variables")

    def _allocate_temporary(self) -> str:
        for index in range(1, 16):
            register = f"r{index}"
            if (
                register not in self._variables.values()
                and register not in self._temporaries
            ):
                self._temporaries.add(register)
                return register
        raise ValueError(
            "C expression requires more temporary registers than ASSAM provides"
        )

    def _release_temporary(self, value, is_temporary: bool) -> None:
        if is_temporary:
            self._temporaries.discard(value)
