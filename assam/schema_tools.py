"""JSON schemaの版と項目の開発者向け表示（schema-show）。

純粋な関数の集まり。ファイルを読むのは list_schemas だけ。
CLIの `assam schema-show` がこれを呼ぶ。版は schema 側の schema_version の const / enum から取り、推測で作らない。
"""

from __future__ import annotations

import json
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parent / "data"


# {"責務": "schemaが宣言するschema_versionの値を取り出す", "処理": ["schema_versionのconstを優先する", "なければenumを使う", "どちらもなければ空の一覧"], "引数": ["schema: 読み込んだJSON schemaのdict"], "戻り値": ["版の整数の一覧（宣言がなければ空）"], "副作用": [], "エラー": []}
def declared_versions(schema: dict) -> list:
    prop = schema.get("properties", {}).get("schema_version", {})
    if isinstance(prop, dict) and "const" in prop:
        return [prop["const"]]
    if isinstance(prop, dict) and isinstance(prop.get("enum"), list):
        return list(prop["enum"])
    return []


# {"責務": "ディレクトリのJSON schemaを一覧し、版と項目を取り出す", "処理": ["*.schema.jsonを名前順に読む", "titleと宣言された版を取り出す", "トップレベルのpropertiesを項目として並べる"], "引数": ["directory: schemaのディレクトリ（省略時は同梱のdata）"], "戻り値": ["{file, title, versions, fields, required}の一覧"], "副作用": ["ファイルを読む"], "エラー": ["壊れたJSONはValueError"]}
def list_schemas(directory: Path = SCHEMA_DIR) -> list[dict]:
    rows = []
    for path in sorted(Path(directory).glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(schema, dict):
            raise ValueError(f"schema is not a JSON object: {path.name}")
        rows.append(
            {
                "file": path.name,
                "title": schema.get("title"),
                "versions": declared_versions(schema),
                "fields": list(schema.get("properties", {}).keys()),
                "required": list(schema.get("required", [])),
            }
        )
    return rows


# {"責務": "schemaの一覧を人が読むテキストにする", "処理": ["ファイルごとに題名・版・項目を1〜2行にする", "版がない場合は-と書く"], "引数": ["rows: list_schemasの戻り値"], "戻り値": ["テキスト（末尾の改行なし）"], "副作用": [], "エラー": []}
def format_text(rows: list[dict]) -> str:
    lines = []
    for row in rows:
        versions = ", ".join(str(v) for v in row["versions"]) or "-"
        lines.append(f"{row['file']}: {row['title']}")
        lines.append(f"  version: {versions}")
        lines.append(f"  fields: {', '.join(row['fields']) or '-'}")
    return "\n".join(lines)
