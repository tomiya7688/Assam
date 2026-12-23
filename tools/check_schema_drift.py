"""CLIのJSON出力と、対応するJSON schemaのトップレベルのキーのずれを検査する。

使い方: python tools/check_schema_drift.py
対象は、出力とschemaの対応が明確な組（PAIRS）だけ。対象外の組は次のとおり。
- schema-show・core derived・target-diff・target-show: 対応するschemaがない、または出力の形がschemaのトップレベルと違う。
- conformance translate: 報告（total・passed・results）で、translation caseの形ではない。
- program-ir-v1: CLIのjson出力は常にv2を出す。
検査の内容は次の2点。
1. 出力はobjectで、すべてのキーがschemaの properties にある。
2. schemaの required のキーが、出力にすべてある。
出力は問題ごとに "DRIFT <schema>: <キー>"。全件OKなら "ok pairs=N"。
ずれがあれば終了コード1、なければ0。
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCHEMA_DIR = ROOT / "assam" / "data"
NOT_OBJECT = "<top-level is not an object>"

# {"責務": "出力とschemaの対応が明確な組（schemaファイル名・CLIの引数）の一覧", "処理": ["CLIを実行し、出力のJSONを得る組を並べる"], "引数": [], "戻り値": ["(schemaファイル名, CLIの引数の列)の組の列"], "副作用": ["なし"], "エラー": ["なし"], "補足": ["json は program-ir-v2 を出す（sum.assam は既定、core-v1 は --profile core）", "conformance show は conformance-case-v1 の形を出す"]}
PAIRS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("program-ir-v2.schema.json", ("json", "examples/sum.assam")),
    (
        "program-ir-v2.schema.json",
        ("json", "--profile", "core", "examples/sum.core-v1.assam"),
    ),
    (
        "conformance-case-v1.schema.json",
        ("conformance", "show", "core1-add-0.json"),
    ),
)


# {"責務": "CLIを標準出力を捕まえて実行し、出力のJSONを読む", "処理": ["main(argv)を実行する", "標準出力をJSONとして読む"], "引数": ["argv: CLIの引数の列"], "戻り値": ["読んだJSON（dictなど）"], "副作用": ["ファイルを読む（CLIの処理による）"], "エラー": ["終了コードが0以外、またはJSONでない時は例外を送出する"]}
def run_cli(argv: tuple[str, ...]) -> Any:
    from assam.cli import main

    args = [str(ROOT / arg) if arg.startswith("examples/") else arg for arg in argv]
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = main(args)
    if code not in (None, 0):
        raise RuntimeError(f"exit code {code}")
    return json.loads(buffer.getvalue())


# {"責務": "schemaのトップレベルのキーと、出力のトップレベルのキーのずれを求める", "処理": ["出力がobjectでなければ NOT_OBJECT を返す", "出力にあってpropertiesにないキーと、requiredにあって出力にないキーを集める"], "引数": ["schema: schemaのdict", "output: CLI出力のJSON"], "戻り値": ["ずれたキーの昇順の一覧（一致なら空）"], "副作用": ["なし"], "エラー": ["なし"]}
def compare_top_level(schema: dict, output: Any) -> list[str]:
    if not isinstance(output, dict):
        return [NOT_OBJECT]
    properties = set(schema.get("properties", {}))
    required = set(schema.get("required", []))
    keys = set(output)
    return sorted((keys - properties) | (required - keys))


# {"責務": "対応する組ごとに出力とschemaを比べ、ずれの行を作る", "処理": ["schemaを読む", "produceで出力を得る", "compare_top_levelで比べる"], "引数": ["pairs: (schemaファイル名, CLIの引数)の列", "produce: 引数から出力を得る関数", "schema_dir: schemaの置き場所"], "戻り値": ["(検査した組の数, 'DRIFT ...'・'FAIL ...'の行の一覧)の組"], "副作用": ["schemaファイルを読む", "produceの副作用を含む"], "エラー": ["出力を得られない組は 'FAIL' の行にする"]}
def check_pairs(
    pairs: tuple[tuple[str, tuple[str, ...]], ...],
    produce: Callable[[tuple[str, ...]], Any],
    schema_dir: Path = SCHEMA_DIR,
) -> tuple[int, list[str]]:
    problems: list[str] = []
    for schema_name, argv in pairs:
        schema = json.loads((schema_dir / schema_name).read_text(encoding="utf-8"))
        try:
            output = produce(argv)
        except Exception as error:  # 出力が得られない組は失敗として報告する
            problems.append(f"FAIL {' '.join(argv)} {error}")
            continue
        for key in compare_top_level(schema, output):
            problems.append(f"DRIFT {schema_name}: {key}")
    return len(pairs), problems


# {"責務": "全ての対応する組を検査し、結果を表示する", "処理": ["PAIRSをcheck_pairsで検査する", "ずれ・失敗の行を表示する", "全件OKなら件数を表示する"], "引数": [], "戻り値": ["0（全件OK）または1（ずれ・失敗あり）"], "副作用": ["標準出力に結果を書く"], "エラー": ["なし（問題は戻り値とする）"]}
def main() -> int:
    count, problems = check_pairs(PAIRS, run_cli)
    for line in problems:
        print(line)
    if problems:
        return 1
    print(f"ok pairs={count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
