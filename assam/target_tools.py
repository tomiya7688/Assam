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


# {"責務": "ディレクトリの対応表を一覧する（ターゲット・実装数・未実装数）", "処理": ["*.mapping.jsonを名前順に読む", "各表の概要を作る"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["{file, architecture, profile, implemented, uncovered}の一覧"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def list_tables(directory: Path) -> list[dict]:
    rows = []
    for path in sorted(Path(directory).glob("*.mapping.json")):
        report = summary(load_mapping(path))
        rows.append(
            {
                "file": path.name,
                "architecture": report["architecture"],
                "profile": report["profile"],
                "implemented": len(report["implemented_core_instructions"]),
                "uncovered": len(report["uncovered_core_instructions"]),
            }
        )
    return rows


# {"責務": "ディレクトリの対応表の網羅状況を、target名の昇順のMarkdown表にする", "処理": ["*.mapping.jsonを名前順に読む", "各表のsummaryからtarget名・実装数・未対応数・総数と未対応命令名を取り出す", "target名(architecture/profile)の昇順に並べ、表の行にする"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["Markdownの表の文字列（末尾に改行）。表がなければ見出しだけ"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def coverage_markdown(directory: Path) -> str:
    rows = []
    for path in sorted(Path(directory).glob("*.mapping.json")):
        report = summary(load_mapping(path))
        label = f"{report['architecture']}/{report['profile']}"
        uncovered = report["uncovered_core_instructions"]
        rows.append(
            (
                label,
                len(report["implemented_core_instructions"]),
                len(uncovered),
                report["core_instructions"],
                ", ".join(uncovered) if uncovered else "なし",
            )
        )
    rows.sort(key=lambda row: row[0])
    lines = [
        "| target | 実装数 | 未対応数 | 総数 | 未対応命令 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for label, implemented, uncovered_count, total, names in rows:
        lines.append(
            f"| {label} | {implemented} | {uncovered_count} | {total} | {names} |"
        )
    return "\n".join(lines) + "\n"


# {"責務": "1つの基底命令について、対応表の版(variant)を表示用に作る", "処理": ["版ごとのwhen条件と展開列(opcodeとoperandの名前)を取り出す", "未実装なら理由を入れる"], "引数": ["mapping: TargetMapping", "mnemonic: 基底命令名"], "戻り値": ["{mnemonic, variants}のdict。未知の名前はKeyError"], "副作用": [], "エラー": ["対応表にない命令名はKeyError"]}
def mnemonic_detail(mapping, mnemonic: str) -> dict:
    if mnemonic not in mapping.variants:
        raise KeyError(f"no mapping for {mnemonic!r}")
    variants = []
    for entry in mapping.variants[mnemonic]:
        if "sequence" in entry:
            variants.append(
                {
                    "when": entry.get("when", {}),
                    "sequence": [
                        {
                            "opcode": step["opcode"],
                            "operands": [
                                f"{op['kind']}[{op['index']}]"
                                if "index" in op
                                else str(op)
                                for op in step["operands"]
                            ],
                        }
                        for step in entry["sequence"]
                    ],
                }
            )
        else:
            variants.append(
                {"when": entry.get("when", {}), "unsupported": entry["unsupported"]}
            )
    return {"mnemonic": mnemonic, "variants": variants}


# {"責務": "2つの対応表で、同じ基底命令の変換が違うものを列挙する", "処理": ["両方の基底命令の集合を比べる", "同じ名前の版の列を比べる"], "引数": ["before: TargetMapping", "after: TargetMapping"], "戻り値": ["{added, removed, changed}のdict"], "副作用": [], "エラー": []}
def diff_mappings(before, after) -> dict:
    old, new = before.variants, after.variants
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": sorted(
            name for name in set(old) & set(new) if old[name] != new[name]
        ),
    }


# {"責務": "ディレクトリの対応表をISAごとにまとめ、表の数・実装命令数・未対応命令数を数える", "処理": ["*.mapping.jsonを名前順に読む", "概要のarchitectureをISAとして使う", "ISAごとに表の数と命令数を足す"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["{isa, tables, implemented, uncovered}の一覧（isaの昇順）"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def isa_summary(directory: Path) -> list[dict]:
    groups: dict[str, dict] = {}
    for path in sorted(Path(directory).glob("*.mapping.json")):
        report = summary(load_mapping(path))
        group = groups.setdefault(
            report["architecture"],
            {
                "isa": report["architecture"],
                "tables": 0,
                "implemented": 0,
                "uncovered": 0,
            },
        )
        group["tables"] += 1
        group["implemented"] += len(report["implemented_core_instructions"])
        group["uncovered"] += len(report["uncovered_core_instructions"])
    return [groups[isa] for isa in sorted(groups)]


# {"責務": "ISAごとの要約を人が読むテキストにする", "処理": ["ISAごとに1行にする"], "引数": ["rows: isa_summaryの戻り値"], "戻り値": ["テキスト（末尾の改行なし）"], "副作用": [], "エラー": []}
def format_isa_text(rows: list[dict]) -> str:
    return "\n".join(
        f"{row['isa']}: tables {row['tables']}, implemented {row['implemented']}, uncovered {row['uncovered']}"
        for row in rows
    )


# {"責務": "ISAごとの要約をMarkdownの表にする", "処理": ["見出し行と区切り行を付ける", "ISAごとに1行を足す"], "引数": ["rows: isa_summaryの戻り値"], "戻り値": ["Markdownの表（末尾の改行なし）"], "副作用": [], "エラー": []}
def format_isa_markdown(rows: list[dict]) -> str:
    lines = [
        "| ISA | 表の数 | 実装命令数 | 未対応命令数 |",
        "| --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| {row['isa']} | {row['tables']} | {row['implemented']} | {row['uncovered']} |"
        for row in rows
    )
    return "\n".join(lines)


# {"責務": "2つの表の差分を、種別・命令名・詳細の影響一覧のMarkdownにする", "処理": ["差分が無ければ「変更なし」を返す", "追加・削除・変更の順に命令ごとに1行を足す", "命令名の縦棒は\\|に置き換える"], "引数": ["diff: diff_mappingsの戻り値（added・removed・changedの一覧）"], "戻り値": ["Markdownの表、または「変更なし」（末尾の改行なし）"], "副作用": [], "エラー": []}
def impact_markdown(diff: dict) -> str:
    if not any(diff.get(key) for key in ("added", "removed", "changed")):
        return "変更なし"
    kinds = (
        ("added", "追加", "変更後の表にだけある命令"),
        ("removed", "削除", "変更前の表にだけある命令"),
        ("changed", "変更", "両方にあるが、変換の内容が違う命令"),
    )
    lines = [
        "| 種別 | 命令名 | 詳細 |",
        "| --- | --- | --- |",
    ]
    for key, kind, detail in kinds:
        for name in diff.get(key, []):
            escaped = str(name).replace("|", "\\|")
            lines.append(f"| {kind} | {escaped} | {detail} |")
    return "\n".join(lines)


# {"責務": "表ごとの未対応のCore v1命令を一覧にする（summaryの未対応の数え方を再利用する）", "処理": ["*.mapping.jsonを名前順に読む", "summaryのuncovered_core_instructionsを取り出す", "表のファイル名と未対応命令名の組を作る"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["{table, unsupported}の一覧（表のファイル名の昇順）。unsupportedは命令名の昇順"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def unsupported_report(directory: Path) -> list[dict]:
    return [
        {
            "table": path.name,
            "unsupported": summary(load_mapping(path))["uncovered_core_instructions"],
        }
        for path in sorted(Path(directory).glob("*.mapping.json"))
    ]


# {"責務": "表ごとの未対応命令を人が読むテキストにする", "処理": ["表ごとに1行にする", "未対応がなければ「なし」と書く"], "引数": ["rows: unsupported_reportの戻り値"], "戻り値": ["テキスト（末尾の改行なし）"], "副作用": [], "エラー": []}
def format_unsupported_text(rows: list[dict]) -> str:
    lines = []
    for row in rows:
        names = ", ".join(row["unsupported"]) if row["unsupported"] else "なし"
        lines.append(f"{row['table']}: 未対応 {len(row['unsupported'])} 件 {names}")
    return "\n".join(lines)
