"""translationケース(L3 golden)の検査: 全件成功・網羅・失敗検出・--updateの範囲・CLI。"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from assam.conformance_translation import load_case, run_translation_dir
from assam.core_parser import CoreParser
from assam.instruction_set import InstructionSet

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "examples/conformance/translation"
VICTIM = "tr-x86-64-arith"


# {"責務": "コーパスを一時ディレクトリへ複製する", "処理": ["*.jsonをコピーする"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": ["複製先のディレクトリ"], "副作用": ["ファイルを書く"], "エラー": []}
def _copy_corpus(tmp_path: Path) -> Path:
    target = tmp_path / "cases"
    target.mkdir()
    for path in CORPUS.glob("*.json"):
        shutil.copy(path, target / path.name)
    return target


# {"責務": "指定ケースの最初の命令のoperandを1つ書き換える", "処理": ["JSONを読み、最初の命令の最後のoperandを変えて書き戻す"], "引数": ["path: ケースのパス"], "戻り値": [], "副作用": ["ファイルを書く"], "エラー": []}
def _break_case(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["expected"]["instructions"][0]["operands"][-1] = 999
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _cases():
    return [
        json.loads(p.read_text(encoding="utf-8")) for p in sorted(CORPUS.glob("*.json"))
    ]


def test_committed_corpus_all_pass():
    report = run_translation_dir(CORPUS)
    failures = [r["id"] for r in report["results"] if r["status"] != "passed"]
    assert failures == []
    assert report["failed"] == 0
    assert report["total"] >= 20


def test_corpus_covers_every_core_instruction():
    used = set()
    for case in _cases():
        program = CoreParser().parse(case["source"]["text"])
        used.update(item.opcode for item in program.instructions)
    assert set(InstructionSet().core_v1_definitions()) <= used


def test_corpus_has_all_shipped_targets():
    shipped = {
        f"examples/targets/{p.name}"
        for p in (ROOT / "examples/targets").glob("*.mapping.json")
    }
    counts = {name: 0 for name in shipped}
    for case in _cases():
        counts[case["target"]] += 1
    assert all(count >= 4 for count in counts.values()), counts


def test_corpus_has_both_hcall_kinds_and_unsupported():
    cases = _cases()
    hcall = [c for c in cases if "hcall" in c["source"]["text"]]
    assert any(not c.get("helpers") for c in hcall)
    assert any(c.get("helpers") for c in hcall)
    unsupported = [c for c in cases if c["expected"].get("kind") == "unsupported"]
    assert unsupported
    # 登録helperでもABIの無いターゲットはunsupportedになる
    assert any(
        c.get("helpers") and c["expected"].get("kind") == "unsupported" for c in cases
    )


def test_changed_expectation_is_detected(tmp_path):
    cases = _copy_corpus(tmp_path)
    _break_case(cases / f"{VICTIM}.json")
    report = run_translation_dir(cases)
    assert report["failed"] == 1
    assert [r["id"] for r in report["results"] if r["status"] == "failed"] == [VICTIM]


def test_empty_directory_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        run_translation_dir(tmp_path)


def test_unknown_key_is_rejected(tmp_path):
    data = json.loads((CORPUS / f"{VICTIM}.json").read_text(encoding="utf-8"))
    data["extra"] = 1
    path = tmp_path / f"{VICTIM}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_case(path)


def test_id_must_match_file_name(tmp_path):
    data = json.loads((CORPUS / f"{VICTIM}.json").read_text(encoding="utf-8"))
    path = tmp_path / "other.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_case(path)


@pytest.mark.parametrize(
    "target",
    [
        "tests/test_conformance_translation.py",
        "../outside.mapping.json",
        "examples/targets/missing.mapping.json",
        "examples/targets/x86-64-sysv-v1.mapping.json/../../../pyproject.toml",
    ],
)
def test_target_outside_shipped_tables_is_rejected(tmp_path, target):
    data = json.loads((CORPUS / f"{VICTIM}.json").read_text(encoding="utf-8"))
    data["target"] = target
    path = tmp_path / f"{VICTIM}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_case(path)


def test_run_without_update_does_not_write(tmp_path):
    cases = _copy_corpus(tmp_path)
    broken = cases / f"{VICTIM}.json"
    _break_case(broken)
    before = broken.read_bytes()
    run_translation_dir(cases, update=False)
    assert broken.read_bytes() == before


def test_update_rewrites_only_failing_cases(tmp_path):
    cases = _copy_corpus(tmp_path)
    broken = cases / f"{VICTIM}.json"
    _break_case(broken)
    snapshot = {p.name: p.read_bytes() for p in cases.glob("*.json")}
    report = run_translation_dir(cases, update=True)
    assert report["updated"] == 1
    assert report["failed"] == 0
    assert report["passed"] + report["failed"] + report["updated"] == report["total"]
    statuses = {r["id"]: r["status"] for r in report["results"]}
    assert statuses[VICTIM] == "updated"
    for path in cases.glob("*.json"):
        if path == broken:
            assert path.read_bytes() != snapshot[path.name]
        else:
            assert path.read_bytes() == snapshot[path.name]
    # 書き換えた結果は元のコーパスと同じ内容に戻る
    assert broken.read_bytes() == (CORPUS / broken.name).read_bytes()
    assert run_translation_dir(cases)["failed"] == 0


def test_cli_translate_passes_on_committed_corpus():
    done = subprocess.run(
        [sys.executable, "-m", "assam.cli", "conformance", "translate"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 failed" in done.stdout
    assert "0 updated" in done.stdout


# {"責務": "--update実行のCLI終了コードが1で、再実行で0になることを検査する", "処理": ["複製コーパスを壊す", "--update付きで実行し1を確認", "--updateなしで再実行し0を確認"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時ディレクトリへ書く"], "エラー": []}
def test_cli_update_exits_one_then_rerun_passes(tmp_path):
    cases = _copy_corpus(tmp_path)
    _break_case(cases / f"{VICTIM}.json")
    base = [sys.executable, "-m", "assam.cli", "conformance", "translate"]
    first = subprocess.run(
        [*base, "--cases", str(cases), "--update"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert first.returncode == 1, first.stdout + first.stderr
    assert "1 updated" in first.stdout
    second = subprocess.run(
        [*base, "--cases", str(cases)], cwd=ROOT, capture_output=True, text=True
    )
    assert second.returncode == 0, second.stdout + second.stderr


# {"責務": "helpersの型違い・重複・範囲外がValueErrorになることを検査する", "処理": ["不正なhelpersを持つケースを書いて読込む"], "引数": ["tmp_path: 一時ディレクトリ", "helpers: 不正な値", "word: メッセージに含まれる語"], "戻り値": [], "副作用": ["一時ディレクトリへ書く"], "エラー": []}
@pytest.mark.parametrize(
    "helpers, word",
    [
        ([1, "1"], "integers"),
        ([1, 1], "unique"),
        ([True], "integers"),
        ([-1], "integers"),
        ([4294967296], "integers"),
    ],
)
def test_invalid_helpers_are_rejected(tmp_path, helpers, word):
    data = json.loads((CORPUS / f"{VICTIM}.json").read_text(encoding="utf-8"))
    data["helpers"] = helpers
    path = tmp_path / f"{VICTIM}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=word):
        load_case(path)
