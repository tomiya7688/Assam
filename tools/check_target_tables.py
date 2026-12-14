"""出荷している v1 対応表を、loaderとCore v1網羅で検査するCIゲート(C3)。

使い方: python tools/check_target_tables.py [表のパス...]
既定は examples/targets/*-v1.mapping.json。次のとき終了コード1。
- 網羅に欠け(宣言の無い命令)や読込みの失敗がある。
- 必須ターゲット(x86-64・aarch64・riscv64)の表で、通常(ordinary)命令がunsupportedになっている。
  abi_primitive(現在はhcallのみ)のunsupportedは例外として許す(宣言は必要)。
- 引数なしの既定実行で、必須ターゲットの表がそろっていない(表を消して通す穴を塞ぐ)。
引数で表を指定した時は、必須ターゲットの表の有無は確認しない。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assam.translator import TargetMappingLoader, TranslationCoverage  # noqa: E402

DEFAULT_TABLES = sorted((ROOT / "examples" / "targets").glob("*-v1.mapping.json"))
# 必須ターゲットの architecture 値(対応表の target.architecture で判定する)
REQUIRED_ARCHITECTURES = ("x86-64", "aarch64", "riscv64")


# {"責務": "1つの対応表を読み、Core v1の網羅と必須ターゲットの通常命令を検査して報告行を作る", "処理": ["loaderで読む(資源・命令の整合を検査)", "網羅を数える", "宣言の無い命令があれば問題にする", "必須ターゲットなら通常命令のunsupportedを問題にする"], "引数": ["path: 対応表のパス"], "戻り値": ["(問題が無いか, 報告行, architecture値またはNone)"], "副作用": ["ファイルを読む"], "エラー": ["読込みの失敗は問題として報告し、例外にしない(architectureはNone)"]}
def _inspect(path):
    try:
        mapping = TargetMappingLoader().load(path)
    except (ValueError, OSError) as error:
        return False, f"FAIL {path.name}: {error}", None
    architecture = mapping.target.get("architecture")
    report = TranslationCoverage().report(mapping)
    if report["missing"]:
        return (
            False,
            f"FAIL {path.name}: missing Core v1 mnemonics: {', '.join(report['missing'])}",
            architecture,
        )
    if architecture in REQUIRED_ARCHITECTURES and report["unsupported_ordinary"]:
        return (
            False,
            f"FAIL {path.name}: ordinary Core v1 mnemonics unsupported on required target "
            f"{architecture}: {', '.join(report['unsupported_ordinary'])}",
            architecture,
        )
    return (
        True,
        (
            f"ok {path.name}: in_scope={len(report['in_scope'])} "
            f"unsupported={len(report['unsupported'])}"
        ),
        architecture,
    )


# {"責務": "1つの対応表を検査し、合否と報告行を返す(既存の呼出し口)", "処理": ["_inspectの合否と報告行を返す"], "引数": ["path: 対応表のパス"], "戻り値": ["(問題が無いか, 報告行)"], "副作用": ["ファイルを読む"], "エラー": ["読込みの失敗は問題として報告し、例外にしない"]}
def check_table(path):
    ok, line, _ = _inspect(path)
    return ok, line


# {"責務": "指定の表(省略時は出荷分)すべてを検査し、結果を表示して終了コードを返す", "処理": ["表ごとに検査する", "既定実行では必須ターゲットの表がそろっているかを検査する", "1つでも問題があれば1を返す"], "引数": ["argv: 表のパスの列(先頭はスクリプト名)"], "戻り値": ["終了コード(0: 全て合格、1: 問題あり)"], "副作用": ["標準出力へ報告を書く", "標準エラーへ表が無い旨を書く"], "エラー": ["表が1つも無ければ1を返す"]}
def main(argv):
    use_defaults = len(argv) <= 1
    paths = [Path(arg) for arg in argv[1:]] or DEFAULT_TABLES
    if not paths:
        print("FAIL: no v1 target tables found", file=sys.stderr)
        return 1
    results = [_inspect(path) for path in paths]
    for _, line, _ in results:
        print(line)
    ok = all(passed for passed, _, _ in results)
    if use_defaults:
        found = {architecture for _, _, architecture in results}
        absent = [name for name in REQUIRED_ARCHITECTURES if name not in found]
        if absent:
            print(
                f"FAIL: required target tables missing: {', '.join(absent)}",
                file=sys.stderr,
            )
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
