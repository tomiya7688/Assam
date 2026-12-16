"""conformanceケースを実装(内蔵のPython参照、または外部コマンド)で実行し、期待値と比較する。"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
from pathlib import Path

from .conformance_case import ConformanceCase
from .core_syntax_error import CoreSyntaxError
from .core_parser import CoreParser
from .parser import parse_program
from .vm import VM, VMError

DEFAULT_STEPS = 100000


# {"責務": "ケース集合を実装で実行し、期待との差分を集計する", "処理": ["ケースを読込み", "各ケースの観測を実装から得る", "期待と比較して結果を積む"], "フィールド": ["impl: 外部コマンド(空ならPython参照実装)", "timeout: 外部コマンドの制限秒数"], "副作用": ["外部コマンドを起動する(指定時)"], "エラー": ["ケースの構造不正はValueError"]}
class ConformanceRunner:
    # {"責務": "runnerを初期化する", "処理": ["実装コマンドを保存", "helpers対応の宣言を保存"], "引数": ["impl: 外部実装のコマンド(文字列、省略時はPython参照)", "timeout: 外部実行の制限秒数", "helpers_supported: 外部実装がenvironment.helpersを理解するならTrue(既定False)"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(
        self,
        impl: str | None = None,
        timeout: float = 60.0,
        *,
        helpers_supported: bool = False,
    ) -> None:
        self.impl = impl
        self.timeout = timeout
        self.helpers_supported = helpers_supported

    # {"責務": "ケースディレクトリ全体を実行して報告を返す", "処理": ["*.jsonを名前順に読込み", "run_casesで実行する"], "引数": ["cases_dir: ケースのディレクトリ"], "戻り値": ["報告dict(total/passed/failed/results)"], "副作用": ["ファイル読込み・外部コマンド起動"], "エラー": ["ケース構造不正・0件はValueError"]}
    def run_directory(self, cases_dir: Path) -> dict:
        cases = [
            ConformanceCase.load(path) for path in sorted(cases_dir.glob("*.json"))
        ]
        return self.run_cases(cases)

    # {"責務": "与えられたケースを実行して件数を集計する", "処理": ["外部実装でhelpers非対応なら、environment.helpersを持つケースを除外して記録する", "除外後0件なら拒否する", "各ケースを実行・比較する", "件数を集計する"], "引数": ["cases: ConformanceCaseの列"], "戻り値": ["報告dict(total/passed/failed/results/skipped)。totalは実行したケース数、skippedは除外したidの列"], "副作用": ["外部コマンドを起動する(指定時)"], "エラー": ["0件(除外後を含む)はValueError"]}
    def run_cases(self, cases) -> dict:
        # 何も検査せずに成功と報告しない(存在しないディレクトリや当たらない絞り込み)
        if not cases:
            raise ValueError("no conformance cases to run")
        skipped = []
        if self.impl is not None and not self.helpers_supported:
            # 古い外部実装はenvironment.helpersを解釈できないため、対応を宣言しない限り渡さない
            runnable = []
            for case in cases:
                if "helpers" in case.data.get("environment", {}):
                    skipped.append(case.id)
                else:
                    runnable.append(case)
            cases = runnable
            if not cases:
                raise ValueError("no conformance cases to run")
        results = [self.run_case(case) for case in cases]
        failed = [item for item in results if item["status"] != "passed"]
        return {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "results": results,
            "skipped": skipped,
        }

    # {"責務": "1ケースを実行して期待と比較する", "処理": ["観測を取得", "期待と一致すれば成功、違えば差分を記録", "実装の失敗は失敗として記録"], "引数": ["case: ケース"], "戻り値": ["結果dict(id, status, expected, actual)"], "副作用": [], "エラー": []}
    def run_case(self, case: ConformanceCase) -> dict:
        expected = case.data["expect"]
        try:
            actual = self._observe(case)
        except Exception as exc:  # 実装の失敗は差分として報告する
            return {
                "id": case.id,
                "status": "error",
                "expected": expected,
                "actual": str(exc),
            }
        comparable = self._restrict(actual, expected)
        # Pythonの==は1とTrueを同じとみなすため、JSON表現で比べる
        same = json.dumps(comparable, sort_keys=True) == json.dumps(
            expected, sort_keys=True
        )
        status = "passed" if same else "failed"
        return {
            "id": case.id,
            "status": status,
            "expected": expected,
            "actual": comparable,
        }

    # {"責務": "期待に含まれる項目だけを観測から取り出す", "処理": ["期待のキーだけを残す"], "引数": ["actual: 観測dict", "expected: 期待dict"], "戻り値": ["比較用dict"], "副作用": [], "エラー": []}
    @staticmethod
    def _restrict(actual: dict, expected: dict) -> dict:
        return {key: actual.get(key) for key in expected}

    # {"責務": "ケースの観測を実装から得る", "処理": ["外部実装ならコマンドを起動してJSONを読む", "内蔵実装ならPython参照で観測する"], "引数": ["case: ケース"], "戻り値": ["観測dict"], "副作用": ["外部コマンドを起動(指定時)"], "エラー": ["外部実装の失敗・不正なJSONでRuntimeError"]}
    def _observe(self, case: ConformanceCase) -> dict:
        if self.impl is None:
            return observe_python(case)
        completed = subprocess.run(
            _command(self.impl, ["conformance-case", str(case.path)]),
            capture_output=True,
            timeout=self.timeout,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(f"implementation exited {completed.returncode}")
        try:
            # 不正なバイトを置換文字へ直して比べないよう、厳密に復号する
            value = json.loads(completed.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"implementation output is not JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise RuntimeError("implementation output must be an object")
        return value


# {"責務": "外部実装のコマンド文字列に引数を付けて、起動できる形にする", "処理": ["Windowsは文字列のまま引数をWindowsの規則で引用して足す", "それ以外はshlexで分割して足す"], "引数": ["impl: 利用者が指定したコマンド文字列(引用符で空白を含むパスを書ける)", "args: 追加する引数"], "戻り値": ["subprocessに渡す文字列(Windows)またはlist"], "副作用": [], "エラー": ["引用符が閉じていなければValueError(Windows以外)"]}
def _command(impl: str, args: list[str]):
    if os.name == "nt":
        return f"{impl} {subprocess.list2cmdline(args)}"
    return [*shlex.split(impl), *args]


# {"責務": "Core v1ケースを参照VMで実行して観測する", "処理": ["テキストをCore v1 parserで読む", "environmentからメモリ・segment・上限・helpersを取る", "CoreVMを実行して観測を返す"], "引数": ["case: Core実行ケース"], "戻り値": ["観測dict"], "副作用": [], "エラー": ["parse/検査違反はValueError"]}
def _observe_core(case: ConformanceCase) -> dict:
    from .core_vm import CoreVM

    program = CoreParser().parse(case.data["source"]["text"])
    env = case.data.get("environment", {})
    vm = CoreVM(
        program,
        memory_bytes=env.get("memory_bytes", 4096),
        segments=env.get("memory_segments", []),
        max_steps=env.get("max_steps", DEFAULT_STEPS),
        # helpersは登録済みhcall番号の列。未指定ならhcallは未知のhelperとしてtrapする
        helpers=env.get("helpers", []),
    )
    return vm.run()


# {"責務": "内蔵のPython参照実装でケースを観測する", "処理": ["parseはCore v1 parserで受理・診断・canonicalを得る", "Coreのexecutionは参照VM、FullのexecutionはFull VMで観測する"], "引数": ["case: ケース"], "戻り値": ["観測dict(accepted/canonical/diagnostics または status/registers/memory_sha256など)"], "副作用": [], "エラー": ["実行前の検査違反はValueErrorなど"]}
def observe_python(case: ConformanceCase) -> dict:
    if case.category == "parse":
        try:
            program = CoreParser().parse(case.data["source"]["text"])
        except CoreSyntaxError as exc:
            return {
                "accepted": False,
                "diagnostics": [
                    {"code": item.code, "line": item.line} for item in exc.diagnostics
                ],
            }
        from .core_emitter import CoreEmitter

        return {"accepted": True, "canonical": CoreEmitter().emit(program)}
    if case.profile == "core":
        return _observe_core(case)
    return _observe_full(case)


# {"責務": "Fullケースを参照VMで実行して観測する", "処理": ["max_stepsまで1命令ずつ実行する", "実行時エラーはtrapped、未停止はlimitにする", "レジスタとメモリを並べる"], "引数": ["case: Full実行ケース"], "戻り値": ["観測dict(status, registers, memory, memory_sha256)"], "副作用": [], "エラー": ["parse/検査違反はValueError"]}
def _observe_full(case: ConformanceCase) -> dict:
    limit = case.data.get("environment", {}).get("max_steps", DEFAULT_STEPS)
    vm = VM(parse_program(case.data["source"]["text"]), profile="full")
    status = None
    try:
        for _ in range(limit):
            if vm.halted:
                break
            vm.step()
    except VMError:  # 参照実装の不具合による他の例外はrunnerがerrorにする
        status = "trapped"
    # 番地は整数と文字列が混ざりうる。整数を数値順で先に並べる
    cells = sorted(
        vm.memory.items(), key=lambda item: (isinstance(item[0], str), item[0])
    )
    memory = {str(address): value for address, value in cells}
    digest = hashlib.sha256(
        "".join(f"{a}:{v}\n" for a, v in cells).encode("utf-8")
    ).hexdigest()
    return {
        "status": status or ("halted" if vm.halted else "limit"),
        "registers": dict(vm.registers),
        "memory": memory,
        "memory_sha256": digest,
    }
