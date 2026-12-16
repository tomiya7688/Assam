"""Core v1の参照VM。Core意味論(設計書 §1〜§3)に従い、観測JSONを返す。"""

from __future__ import annotations

from .core_memory import DEFAULT_MEMORY_BYTES, CoreMemory
from .core_program_check import CoreProgramValidator
from .core_trap import CoreTrap
from .ir import Instruction, Program, Register
from .runtime_helpers import call_helper, is_implemented

DEFAULT_MAX_STEPS = 100000
MODULO = 2**64
_SIGN = 2**63
_LOAD_WIDTH = {
    "ld8u": (1, False),
    "ld16u": (2, False),
    "ld32u": (4, False),
    "ld64": (8, False),
    "ld8s": (1, True),
    "ld16s": (2, True),
    "ld32s": (4, True),
}
_STORE_WIDTH = {"st8": 1, "st16": 2, "st32": 4, "st64": 8}


# {"責務": "符号付き値(2の補数)として解釈する", "処理": ["上位ビットが立っていれば負数にする"], "引数": ["value: 0〜2^64-1の値"], "戻り値": ["符号付き整数"], "副作用": [], "エラー": []}
def _signed(value: int) -> int:
    return value - MODULO if value >= _SIGN else value


# {"責務": "Core v1の参照VM。命令を順に実行し、停止・trap・上限到達を観測する", "処理": ["load時検査", "命令を実行しtrapは副作用なしで止める", "観測JSONを作る"], "フィールド": ["program: 検査済みProgram", "registers: r0〜r31(r0は常に0)", "memory: CoreMemory", "pc: 命令index", "max_steps: 実行上限", "trap: trap時の観測(なければNone)"], "副作用": ["実行中にregisters・memoryを更新する"], "エラー": ["load時の検査違反はValueError"]}
class CoreVM:
    # {"責務": "VMを初期化する", "処理": ["Programを検査", "レジスタ・メモリを初期化", "labelを命令indexとして保持", "登録helper番号を検査して集合にする"], "引数": ["program: Core v1のProgram", "memory_bytes: メモリ量", "segments: 初期メモリsegment", "max_steps: 命令実行の上限", "helpers: 登録するhelper番号の列(省略時は空)"], "戻り値": [], "副作用": [], "エラー": ["検査違反・segment不正・helper番号の不正・未実装・重複はValueError"]}
    def __init__(
        self,
        program: Program,
        *,
        memory_bytes: int = DEFAULT_MEMORY_BYTES,
        segments=(),
        max_steps: int = DEFAULT_MAX_STEPS,
        helpers=(),
    ) -> None:
        CoreProgramValidator().check(program)
        if type(max_steps) is not int or max_steps < 0:
            raise ValueError("max_steps must be a non-negative integer")
        self.helpers = self._check_helpers(helpers)
        self.program = program
        self.registers = [0] * 32
        self.memory = CoreMemory(memory_bytes, segments)
        self.pc = 0
        self.max_steps = max_steps
        self.trap: dict | None = None
        self._handlers = self._build_handlers()

    # {"責務": "登録helper番号の列を検査し、frozensetにする", "処理": ["各要素がint(boolを除く)で[0, 2^32-1]か確かめる", "実装済みの登録表にある番号か確かめる", "重複を拒否する"], "引数": ["helpers: helper番号の反復可能な値"], "戻り値": ["番号のfrozenset"], "副作用": [], "エラー": ["不正・未実装・重複でValueError"]}
    @staticmethod
    def _check_helpers(helpers) -> frozenset:
        numbers = list(helpers)
        for number in numbers:
            if type(number) is not int or not 0 <= number <= 2**32 - 1:
                raise ValueError("helpers must be integers in [0, 2^32-1]")
            if not is_implemented(number):
                raise ValueError(
                    f"helper {number} is not an implemented registry helper"
                )
        if len(set(numbers)) != len(numbers):
            raise ValueError("helpers must not contain duplicates")
        return frozenset(numbers)

    # {"責務": "命令名から実行関数の表を作る", "処理": ["各命令の処理を対応づける"], "引数": [], "戻り値": ["命令名から関数の辞書"], "副作用": [], "エラー": []}
    def _build_handlers(self) -> dict:
        table = {
            "const": self._const,
            "halt": self._halt,
            "jal": self._jal,
            "jr": self._jr,
            "trap": self._trap,
            "hcall": self._hcall,
            "brz": self._brz,
            "brnz": self._brnz,
        }

        for name in _LOAD_WIDTH:
            table[name] = self._load(name)
        for name in _STORE_WIDTH:
            table[name] = self._store(name)
        for name in (
            "add",
            "mul",
            "mulhu",
            "mulhs",
            "divu",
            "divs",
            "and",
            "xor",
            "shl",
            "shr",
        ):
            table[name] = self._binary(name)
        return table

    # {"責務": "実行を最後まで行い、観測JSONを返す", "処理": ["命令を最大max_steps回実行", "haltで停止、trapで中断、上限で打ち切り", "観測を作る"], "引数": [], "戻り値": ["観測dict(status, trap(trap時のみ), registers, memory_sha256)"], "副作用": ["VMの状態を更新する"], "エラー": []}
    def run(self) -> dict:
        if not self.program.instructions:
            self.trap = CoreTrap("invalid_jump_target", target="0").as_dict(0)
            return self.observe("trapped")
        for _ in range(self.max_steps):
            try:
                halted = self.step()
            except CoreTrap as exc:
                self.trap = exc.as_dict(self.pc)
                return self.observe("trapped")
            if halted:
                return self.observe("halted")
        return self.observe("limit")

    # {"責務": "現在の命令を1つ実行する", "処理": ["命令を取得し対応する処理を呼ぶ", "haltならTrue", "次のpcが範囲外なら末尾越えtrap", "pcを進める"], "引数": [], "戻り値": ["haltに到達したらTrue、それ以外False"], "副作用": ["状態を更新する(trapなら更新しない)"], "エラー": ["CoreTrapを送出する"]}
    def step(self) -> bool:
        instruction: Instruction = self.program.instructions[self.pc]
        next_pc = self._handlers[instruction.opcode](instruction)
        if next_pc is None:
            return True
        if next_pc >= len(self.program.instructions):
            raise CoreTrap("invalid_jump_target", target=str(next_pc))
        self.pc = next_pc
        return False

    # {"責務": "観測JSONを作る", "処理": ["status・trap・レジスタ(10進文字列)・メモリのSHA-256を並べる"], "引数": ["status: halted/trapped/limit"], "戻り値": ["観測dict"], "副作用": [], "エラー": []}
    def observe(self, status: str) -> dict:
        value = {
            "status": status,
            "registers": [str(r) for r in self.registers],
            "memory_sha256": self.memory.sha256(),
        }
        if self.trap is not None:
            value["trap"] = self.trap
        return value

    # {"責務": "オペランドの値を読む(レジスタは現在値、即値は2^64の剰余)", "処理": ["Registerはレジスタ値、Immediateはmod 2^64"], "引数": ["operand: 型付きoperand"], "戻り値": ["0〜2^64-1の値"], "副作用": [], "エラー": []}
    def _value(self, operand) -> int:
        if isinstance(operand, Register):
            return self.registers[operand.index]
        return operand.value % MODULO

    # {"責務": "書き込み先レジスタに値を書く(r0は破棄)", "処理": ["r0なら何もしない", "それ以外は値を2^64で丸めて保存"], "引数": ["operand: 書き込み先Register", "value: 書く値"], "戻り値": [], "副作用": ["レジスタを更新する"], "エラー": []}
    def _set(self, operand, value: int) -> None:
        if operand.index != 0:
            self.registers[operand.index] = value % MODULO

    # {"責務": "分岐先labelの命令indexを返す", "処理": ["Symbolの名前を命令indexへ変換"], "引数": ["operand: Symbol"], "戻り値": ["命令index"], "副作用": [], "エラー": []}
    def _target(self, operand) -> int:
        return self.program.labels[operand.name]

    def _next(self, instruction: Instruction) -> int:  # 次の命令index
        return self.pc + 1

    def _const(self, i):
        self._set(i.operands[0], i.operands[1].value)
        return self._next(i)

    def _halt(self, i):
        return None

    def _jal(self, i):
        self._set(i.operands[0], self.pc + 1)
        return self._target(i.operands[1])

    def _jr(self, i):
        target = self._value(i.operands[0])
        if target >= len(self.program.instructions):
            raise CoreTrap("invalid_jump_target", target=str(target))
        return target

    def _trap(self, i):
        raise CoreTrap("explicit", code=i.operands[0].value)

    # {"責務": "hcallを実行する。登録済みの番号は登録表のhelperを呼び、未登録の番号はunknown_helper trapにする", "処理": ["即値の番号が登録集合にあるか確かめる", "ないならunknown_helper trap(副作用なし)", "次のpcが範囲外ならhelperを呼ぶ前にinvalid_jump_target trap(副作用なし)", "あればr1〜r6を引数にhelperを呼ぶ", "結果をr1・r2へ書き、次の命令へ進む(r0は書かない)"], "引数": ["i: hcallの命令"], "戻り値": ["次の命令index"], "副作用": ["登録済みで末尾でなければr1・r2とメモリを更新する"], "エラー": ["未登録番号はCoreTrap(unknown_helper)", "末尾のhcallはCoreTrap(invalid_jump_target)"]}
    def _hcall(self, i):
        # 番号は登録表(assam/data/runtime_helper_registry.json)のhelperを指す。helper自身はtrapせず、statusを結果で返す
        number = i.operands[0].value
        if number not in self.helpers:
            raise CoreTrap("unknown_helper", id=number)
        # 次のpcをhelper呼び出しの前に確かめる(末尾のhcallは副作用なしでtrapにする。step()と同じ検査)
        next_pc = self._next(i)
        if next_pc >= len(self.program.instructions):
            raise CoreTrap("invalid_jump_target", target=str(next_pc))
        r1, r2 = call_helper(number, self.registers[1:7], self.memory)
        self.registers[1] = r1
        self.registers[2] = r2
        return next_pc

    # {"責務": "0との比較分岐を実行する(brz: 0なら分岐、brnz: 0でなければ分岐)", "処理": ["値が条件を満たせば分岐先のindex、そうでなければ次の命令"], "引数": ["i: 命令"], "戻り値": ["次のpc"], "副作用": [], "エラー": []}
    def _brz(self, i):
        return (
            self._target(i.operands[1])
            if self._value(i.operands[0]) == 0
            else self._next(i)
        )

    def _brnz(self, i):
        return (
            self._target(i.operands[1])
            if self._value(i.operands[0]) != 0
            else self._next(i)
        )

    # {"責務": "メモリ読み込み命令を作る", "処理": ["有効アドレスを求める", "範囲を検査してから読む", "符号・ゼロ拡張して書く"], "引数": ["name: 命令名"], "戻り値": ["命令の処理関数"], "副作用": ["レジスタを更新する"], "エラー": ["範囲外はCoreTrap"]}
    def _load(self, name: str):
        width, signed = _LOAD_WIDTH[name]

        def handler(i):
            ea = (self._value(i.operands[1]) + i.operands[2].value) % MODULO
            value = self.memory.read(ea, width, self.pc)
            if signed and value >= 1 << (8 * width - 1):
                value -= 1 << (8 * width)
            self._set(i.operands[0], value)
            return self._next(i)

        return handler

    # {"責務": "メモリ書き込み命令を作る", "処理": ["有効アドレスを求める", "範囲を検査してから書く"], "引数": ["name: 命令名"], "戻り値": ["命令の処理関数"], "副作用": ["メモリを更新する"], "エラー": ["範囲外はCoreTrap(書かない)"]}
    def _store(self, name: str):
        width = _STORE_WIDTH[name]

        def handler(i):
            ea = (self._value(i.operands[1]) + i.operands[2].value) % MODULO
            self.memory.write(ea, width, self._value(i.operands[0]), self.pc)
            return self._next(i)

        return handler

    # {"責務": "2項演算命令を作る", "処理": ["演算を選ぶ", "除数0はdiv_by_zeroのtrap", "結果を書く"], "引数": ["name: 命令名"], "戻り値": ["命令の処理関数"], "副作用": ["レジスタを更新する"], "エラー": ["除数0はCoreTrap"]}
    def _binary(self, name: str):
        def check_divisor(b):
            if b == 0:
                raise CoreTrap("div_by_zero")

        def divu(a, b):
            check_divisor(b)
            return a // b

        def divs(a, b):  # 商は0方向へ丸める。MIN / -1 は折返しでMINになる
            check_divisor(b)
            sa, sb = _signed(a), _signed(b)
            return (
                -(abs(sa) // abs(sb)) if (sa < 0) != (sb < 0) else abs(sa) // abs(sb)
            ) % MODULO

        operations = {
            "add": lambda a, b: a + b,
            "mul": lambda a, b: a * b,
            "mulhu": lambda a, b: (a * b) >> 64,
            "mulhs": lambda a, b: (_signed(a) * _signed(b)) >> 64,
            "divu": divu,
            "divs": divs,
            "and": lambda a, b: a & b,
            "xor": lambda a, b: a ^ b,
            "shl": lambda a, b: a << (b & 63),
            "shr": lambda a, b: a >> (b & 63),
        }
        operation = operations[name]

        def handler(i):
            result = operation(self._value(i.operands[1]), self._value(i.operands[2]))
            self._set(i.operands[0], result % MODULO)
            return self._next(i)

        return handler
