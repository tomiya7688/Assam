"""出荷している v1 対応表を、loaderとCore v1網羅で検査するCIゲート(C3)。

使い方: python tools/check_target_tables.py [表のパス...]
既定は examples/targets/*-v1.mapping.json。網羅に欠けや読込みの失敗があれば終了コード1。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assam.translator import TargetMappingLoader, TranslationCoverage  # noqa: E402

DEFAULT_TABLES = sorted((ROOT / "examples" / "targets").glob("*-v1.mapping.json"))


# {"責務": "1つの対応表を読み、Core v1の網羅を検査して報告行を作る", "処理": ["loaderで読む(資源・命令の整合を検査)", "網羅を数える", "宣言の無い命令があれば問題にする"], "引数": ["path: 対応表のパス"], "戻り値": ["(問題が無いか, 報告行)"], "副作用": ["ファイルを読む"], "エラー": ["読込みの失敗は問題として報告し、例外にしない"]}
def check_table(path):
    try:
        mapping = TargetMappingLoader().load(path)
    except (ValueError, OSError) as error:
        return False, f"FAIL {path.name}: {error}"
    report = TranslationCoverage().report(mapping)
    if report["missing"]:
        return (
            False,
            f"FAIL {path.name}: missing Core v1 mnemonics: {', '.join(report['missing'])}",
        )
    return True, (
        f"ok {path.name}: in_scope={len(report['in_scope'])} "
        f"unsupported={len(report['unsupported'])}"
    )


# {"責務": "指定の表(省略時は出荷分)すべてを検査し、結果を表示して終了コードを返す", "処理": ["表ごとに検査する", "1つでも問題があれば1を返す"], "引数": ["argv: 表のパスの列(先頭はスクリプト名)"], "戻り値": ["終了コード(0: 全て合格、1: 問題あり)"], "副作用": ["標準出力へ報告を書く"], "エラー": ["表が1つも無ければ1を返す"]}
def main(argv):
    paths = [Path(arg) for arg in argv[1:]] or DEFAULT_TABLES
    if not paths:
        print("FAIL: no v1 target tables found", file=sys.stderr)
        return 1
    results = [check_table(path) for path in paths]
    for _, line in results:
        print(line)
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
