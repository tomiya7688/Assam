"""命令×ターゲットの対応差分マトリクス（Markdown / JSON）。

行は基底のCore v1命令、列はターゲット（architecture/profile）。
対応判定は target_tools.summary の implemented_core_instructions をそのまま使う。
CLIの `assam target-matrix` がこれを呼ぶ。
"""

from __future__ import annotations

from pathlib import Path

from .instruction_set import InstructionSet
from .target_tools import load_mapping, summary


# {"責務": "ディレクトリの対応表を、ターゲット名の昇順で命令ごとの対応状況にする", "処理": ["*.mapping.jsonを名前順に読む", "summaryのimplemented_core_instructionsを対応済みの集合にする", "ターゲット名(architecture/profile)の昇順に並べる", "基底のCore v1命令名の昇順ごとに、各ターゲットのyes/noを決める"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["{targets, rows}。targetsはターゲット名の昇順、rowsは{instruction, cells}の命令名の昇順。cellsはターゲット名→\"yes\"か\"no\""], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def matrix_rows(directory: Path) -> dict:
    tables = []
    for path in sorted(Path(directory).glob("*.mapping.json")):
        report = summary(load_mapping(path))
        label = f"{report['architecture']}/{report['profile']}"
        tables.append((label, set(report["implemented_core_instructions"])))
    tables.sort(key=lambda table: table[0])
    basis = sorted(InstructionSet().core_v1_definitions())
    rows = []
    for name in basis:
        cells = {
            label: ("yes" if name in implemented else "no")
            for label, implemented in tables
        }
        rows.append({"instruction": name, "cells": cells})
    return {"targets": [label for label, _ in tables], "rows": rows}


# {"責務": "命令×ターゲットの対応差分マトリクスをMarkdownの表にする", "処理": ["matrix_rowsで行と列を作る", "先頭列に命令名、以降にターゲット名の見出しを置く", "各命令の行に yes/no を並べる"], "引数": ["directory: 対応表のディレクトリ"], "戻り値": ["Markdownの表の文字列（末尾に改行）。ターゲットがなければ命令名の列だけ"], "副作用": ["ファイルを読む"], "エラー": ["不正な表はValueError"]}
def matrix_markdown(directory: Path) -> str:
    matrix = matrix_rows(directory)
    targets = matrix["targets"]
    header = "| 命令 | " + " | ".join(targets) + " |" if targets else "| 命令 |"
    separator = "| --- " + "| --- " * len(targets) + "|"
    lines = [header, separator]
    for row in matrix["rows"]:
        cells = [row["cells"][label] for label in targets]
        lines.append("| " + " | ".join([row["instruction"], *cells]) + " |")
    return "\n".join(lines) + "\n"
