"""Static summaries and control-flow analysis for ASSAM programs."""

from __future__ import annotations

from collections import Counter, deque

from .core_program_check import CoreProgramValidator
from .instruction_set import DEFAULT_REGISTER_COUNT, InstructionSet
from .ir import Program, Register, Symbol

# Core v1のeffects.controlを、解析が使う既存のflow名へ写す
_V1_FLOW = {
    "next": "next",
    "jump": "jump",
    "conditional": "conditional",
    "link": "call",
    "indirect": "return",
    "halt": "halt",
    "trap": "halt",
    "call": "call",
    "return": "return",
}


def _target_index(program: Program, operand) -> int:
    """Resolve a control-flow operand to an instruction index."""
    if isinstance(operand, Symbol):
        return program.labels[operand.name]
    return operand.value


# {"責務": "Core v1の定義を、解析が使う旧来の定義の形へ写す", "処理": ["operandの読み書き位置とメモリ効果を写す", "effects.controlをflow名へ写す", "分岐先のoperand位置(symbol)を記録する"], "引数": ["entry: Core v1の命令定義"], "戻り値": ["解析用の定義dict"], "副作用": [], "エラー": []}
def _core_v1_view(entry: dict) -> dict:
    operands = entry["operands"]
    target_positions = [
        i for i, operand in enumerate(operands) if operand["kind"] == "symbol"
    ]
    return {
        "read_operands": tuple(
            i for i, o in enumerate(operands) if o["access"] == "read"
        ),
        "write_operands": tuple(
            i for i, o in enumerate(operands) if o["access"] == "write"
        ),
        "data_memory_effects": dict(entry["effects"]["memory"]),
        "flow": _V1_FLOW[entry["effects"]["control"]],
        "target_position": target_positions[0] if target_positions else 0,
    }


class ProgramAnalyzer:
    """Produce deterministic instruction, register, and CFG summaries."""

    def __init__(self, register_count: int = DEFAULT_REGISTER_COUNT) -> None:
        self.instruction_set = InstructionSet(register_count)
        self._core_v1 = False
        self._v1_entries: dict = {}

    def analyze(self, program: Program, *, profile: str | None = None) -> dict:
        """Validate and summarize a program without executing it."""
        profile = self.instruction_set.resolve_profile(program, profile)
        self._core_v1 = profile == "core-v1"
        if self._core_v1:
            CoreProgramValidator().check(program)
            self._v1_entries = InstructionSet().core_v1_definitions()
        else:
            self.instruction_set.validate(program, profile=profile)
        count = len(program.instructions)
        opcode_counts: Counter[str] = Counter()
        reads: Counter[str] = Counter()
        writes: Counter[str] = Counter()
        data_memory_read_instructions = 0
        data_memory_write_instructions = 0

        for instruction in program.instructions:
            op = instruction.opcode.lower()
            definition = self._definition(op)
            opcode_counts[self._canonical(op)] += 1
            read_operands = definition["read_operands"]
            write_operands = definition["write_operands"]
            memory_effects = definition["data_memory_effects"]
            data_memory_read_instructions += int(memory_effects["read"])
            data_memory_write_instructions += int(memory_effects["write"])
            for index, operand in enumerate(instruction.operands):
                if not isinstance(operand, Register):
                    continue
                if index in read_operands:
                    reads[operand.name] += 1
                if index in write_operands:
                    writes[operand.name] += 1

        leaders = self._leaders(program)
        blocks = self._blocks(program, leaders)
        block_by_instruction = {
            instruction_index: block_index
            for block_index, block in enumerate(blocks)
            for instruction_index in range(block["start"], block["end"] + 1)
        }
        for block in blocks:
            terminal_index = block["end"]
            terminal = program.instructions[terminal_index]
            block["successors"] = sorted(
                {
                    block_by_instruction[target]
                    for target in self._successor_instructions(
                        program, terminal_index, terminal
                    )
                    if target in block_by_instruction
                }
            )

        reachable_blocks = self._reachable_blocks(blocks)
        unreachable = [
            instruction_index
            for block_index, block in enumerate(blocks)
            if block_index not in reachable_blocks
            for instruction_index in range(block["start"], block["end"] + 1)
        ]
        edges = [
            {"from": block_index, "to": target}
            for block_index, block in enumerate(blocks)
            for target in block["successors"]
        ]
        return {
            "profile": profile,
            "instruction_count": count,
            "opcode_counts": dict(sorted(opcode_counts.items())),
            "register_reads": dict(sorted(reads.items())),
            "register_writes": dict(sorted(writes.items())),
            "data_memory_read_instructions": data_memory_read_instructions,
            "data_memory_write_instructions": data_memory_write_instructions,
            "labels": dict(sorted(program.labels.items())),
            "basic_blocks": blocks,
            "control_flow_edges": edges,
            "reachable_blocks": sorted(reachable_blocks),
            "unreachable_instructions": unreachable,
        }

    def format_text(self, report: dict) -> str:
        """Format an analysis report for a terminal."""
        lines = [f"Instructions: {report['instruction_count']}", "Opcodes:"]
        if report["opcode_counts"]:
            lines.extend(
                f"  {name}: {count}" for name, count in report["opcode_counts"].items()
            )
        else:
            lines.append("  (none)")
        lines.append(
            "Register reads: " + self._format_registers(report["register_reads"])
        )
        lines.append(
            "Register writes: " + self._format_registers(report["register_writes"])
        )
        lines.append(
            f"Data-memory read instructions: {report['data_memory_read_instructions']}"
        )
        lines.append(
            f"Data-memory write instructions: {report['data_memory_write_instructions']}"
        )
        lines.append(f"Basic blocks: {len(report['basic_blocks'])}")
        lines.append(
            "Control-flow edges: "
            + (
                ", ".join(
                    f"B{edge['from']}->B{edge['to']}"
                    for edge in report["control_flow_edges"]
                )
                or "(none)"
            )
        )
        lines.append(
            "Unreachable instructions: "
            + (", ".join(map(str, report["unreachable_instructions"])) or "(none)")
        )
        return "\n".join(lines)

    # {"責務": "命令の解析用定義を返す(profileに応じてCore v1か旧来の定義)", "処理": ["v1ならCore v1定義を写して返す", "それ以外は旧来の定義を返す"], "引数": ["opcode: 命令名"], "戻り値": ["解析用の定義dict"], "副作用": [], "エラー": []}
    def _definition(self, opcode: str) -> dict:
        if self._core_v1:
            return _core_v1_view(self._v1_entries[opcode.lower()])
        return self.instruction_set.definition(opcode)

    # {"責務": "命令名の正式名を返す", "処理": ["v1は小文字のまま、旧来は正式名へ変換"], "引数": ["opcode: 命令名"], "戻り値": ["正式名"], "副作用": [], "エラー": []}
    def _canonical(self, opcode: str) -> str:
        return (
            opcode.lower()
            if self._core_v1
            else self.instruction_set.canonical_opcode(opcode)
        )

    def _leaders(self, program: Program) -> list[int]:
        count = len(program.instructions)
        if count == 0:
            return []
        leaders = {0}
        for index, instruction in enumerate(program.instructions):
            definition = self._definition(instruction.opcode)
            flow = definition["flow"]
            if flow in {"jump", "conditional", "call"}:
                target = instruction.operands[definition.get("target_position", 0)]
                leaders.add(_target_index(program, target))
            if flow in {"jump", "conditional", "call", "return", "halt"}:
                if index + 1 < count:
                    leaders.add(index + 1)
        return sorted(leaders)

    def _blocks(self, program: Program, leaders: list[int]) -> list[dict]:
        blocks = []
        for block_index, start in enumerate(leaders):
            end = (
                leaders[block_index + 1] - 1
                if block_index + 1 < len(leaders)
                else len(program.instructions) - 1
            )
            blocks.append(
                {"id": block_index, "start": start, "end": end, "successors": []}
            )
        return blocks

    def _successor_instructions(
        self, program: Program, index: int, instruction
    ) -> list[int]:
        definition = self._definition(instruction.opcode)
        flow = definition["flow"]
        count = len(program.instructions)
        target = (
            instruction.operands[definition.get("target_position", 0)]
            if flow in {"jump", "conditional", "call"}
            else None
        )
        if flow in {"halt", "return"}:
            return []
        if flow == "jump":
            return [_target_index(program, target)]
        if flow in {"conditional", "call"}:
            result = [_target_index(program, target)]
            if index + 1 < count:
                result.append(index + 1)
            return result
        return [index + 1] if index + 1 < count else []

    def _reachable_blocks(self, blocks: list[dict]) -> set[int]:
        if not blocks:
            return set()
        reached = {0}
        pending = deque([0])
        while pending:
            current = pending.popleft()
            for successor in blocks[current]["successors"]:
                if successor not in reached:
                    reached.add(successor)
                    pending.append(successor)
        return reached

    def _format_registers(self, registers: dict[str, int]) -> str:
        return (
            ", ".join(f"{name}({count})" for name, count in registers.items())
            or "(none)"
        )
