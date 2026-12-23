"""conformanceケースごとの実行時間を測り、遅い順に報告する。

既存の ConformanceRunner.run_case を1件ずつ呼んで時間を測るだけで、実行器は新しく作らない。
CLIの `assam conformance timing` がこれを呼ぶ。
"""

from __future__ import annotations

import time
from pathlib import Path

from .conformance_case import ConformanceCase
from .conformance_runner import ConformanceRunner


# {"責務": "ケースディレクトリの各ケースを既存の実行器で実行し、実行時間を遅い順に返す", "処理": ["*.jsonを名前順に読込む", "各ケースをConformanceRunner.run_caseで実行し、time.perf_counterで前後の時刻から秒を求める", "実行時間の降順に並べ、top件を返す"], "引数": ["directory: ケースのディレクトリ", "top: 返す件数(既定10、1以上)"], "戻り値": ["[{case: ケースid, seconds: 実行時間(秒)}] を実行時間の降順で最大top件"], "副作用": ["ファイル読込み。外部実装は使わず内蔵の参照実装で実行する"], "エラー": ["ケース構造不正・0件・top不正はValueError"]}
def time_cases(directory: Path, top: int = 10) -> list[dict]:
    if top < 1:
        raise ValueError("top must be at least 1")
    paths = sorted(Path(directory).glob("*.json"))
    if not paths:
        raise ValueError("no conformance cases to time")
    runner = ConformanceRunner()
    timed = []
    for path in paths:
        # 読込みは計測の外に置き、実行器の時間だけを測る
        case = ConformanceCase.load(path)
        started = time.perf_counter()
        # 結果の合否は報告の対象外(時間だけを見る)
        runner.run_case(case)
        elapsed = time.perf_counter() - started
        timed.append({"case": case.id, "seconds": elapsed})
    # 同じ時間の並びは名前順を保つ(sortedは安定)
    timed.sort(key=lambda item: item["seconds"], reverse=True)
    return [
        {"case": item["case"], "seconds": round(item["seconds"], 6)}
        for item in timed[:top]
    ]
