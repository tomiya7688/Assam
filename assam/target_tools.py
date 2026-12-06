"""ターゲット対応表の開発者向け操作（概要・展開）。

純粋な関数の集まり。ファイルを読むのは load_mapping だけ。
CLIの `assam target-show` と `assam target-expand` がこれを呼ぶ。
"""

from __future__ import annotations

from pathlib import Path

from .core_parser import CoreParser
from .instruction_set import InstructionSet
from .translator.expanded import FrameSlot
from .translator.expander import MappingExpander
from .translator.mapping_loader import TargetMappingLoader


# {"責務": "対応表ファイルを検査つきで読む", "処理": ["TargetMappingLoaderで読む"], "引数": ["path: 対応表のJSONパス"], "戻り値": ["TargetMapping"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def load_mapping(path: Path):
    return TargetMappingLoader().load(Path(path))


# {"責務": "対応表の概要（ターゲット設定・資源・命令ごとの版数と列の長さ・未対応の基底命令）を作る", "処理": ["target・resourcesの要点を取り出す", "variantsの命令ごとに版数と列の長さを数える", "基底29命令のうち対応表にないものを集める"], "引数": ["mapping: TargetMapping"], "戻り値": ["概要dict"], "副作用": [], "エラー": []}
def summary(mapping) -> dict:
    target = mapping.target
    resources = mapping.resources
    basis = sorted(InstructionSet().core_v1_definitions())
    variants = {}
    for name, entries in sorted(mapping.variants.items()):
        implemented = [e for e in entries if "sequence" in e]
        variants[name] = {
            "variants": len(entries),
            "implemented": len(implemented),
            "sequence_lengths": [len(e["sequence"]) for e in implemented],
            "unsupported_reason": next(
                (e["unsupported"] for e in entries if "unsupported" in e), None
            ),
        }
    implemented_names = [n for n, v in variants.items() if v["implemented"] > 0]
    return {
        "architecture": target["architecture"],
        "profile": target["profile"],
        "byte_order": target["byte_order"],
        "features": sorted(target.get("features", [])),
        "scratch_registers": list(resources.scratch),
        "core_instructions": len(mapping.variants),
        "implemented_core_instructions": implemented_names,
        "uncovered_core_instructions": [n for n in basis if n not in implemented_names],
        "variants": variants,
    }


# {"責務": "展開後のoperandを読みやすい文字列にする", "処理": ["フレームのスロットは[base+offset]", "それ以外は文字列にする"], "引数": ["operand: 展開後のoperand"], "戻り値": ["文字列"], "副作用": [], "エラー": []}
def _render_operand(operand) -> str:
    if isinstance(operand, FrameSlot):
        return f"[{operand.base}+{operand.offset}]"
    return str(operand)


# {"責務": "派生を含まない基底のCore v1 textを対応表で展開し、ターゲット命令の一覧にする", "処理": ["構文を検査して解析する", "MappingExpanderで展開する", "各命令の元の位置・名前・operandを並べる"], "引数": ["mapping: TargetMapping", "source: Core v1 text"], "戻り値": ["{source_index, opcode, operands}の一覧"], "副作用": [], "エラー": ["構文・検査違反はCoreSyntaxErrorかValueError"]}
def expand_text(mapping, source) -> list[dict]:
    program = CoreParser().parse(source)
    expanded = MappingExpander(mapping).expand(program)
    return [
        {
            "source_index": item.source_index,
            "opcode": item.opcode,
            "operands": [_render_operand(op) for op in item.operands],
        }
        for item in expanded
    ]
