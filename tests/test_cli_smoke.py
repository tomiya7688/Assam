"""CLI smoke: each command works on the shipped examples; errors exit non-zero without a traceback."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_run_example():
    result = cli("run", "examples/sum.assam")
    assert result.returncode == 0, result.stderr
    assert "42" in result.stdout


def test_json_core_v1_profile():
    result = cli(
        "json", "examples/sum.core-v1.assam", "--profile", "core", "--core-version", "1"
    )
    assert result.returncode == 0, result.stderr
    assert '"version": "1"' in result.stdout


# {"責務": "版を省略したjson --profile coreがCore v1を出すことを検査する", "処理": ["Core v1の例を変換する", "印と--spelling指定を確認する"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
def test_json_core_profile_defaults_to_v1():
    result = cli("json", "examples/sum.core-v1.assam", "--profile", "core")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["profile"] == {
        "name": "Assam Core",
        "version": "1",
        "registry_schema_version": 3,
    }
    full = cli(
        "json",
        "examples/sum.core-v1.assam",
        "--profile",
        "core",
        "--spelling",
        "short",
    )
    assert full.stdout == result.stdout


def test_from_c_example():
    result = cli("from-c", "examples/sum.c")
    assert result.returncode == 0, result.stderr
    assert "halt" in result.stdout
    assert "Move" not in result.stdout


def test_analyze_example():
    result = cli("analyze", "examples/sum.assam", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert '"instruction_count"' in result.stdout


def test_missing_file_is_a_diagnostic_not_a_traceback():
    result = cli("run", "does-not-exist.assam")
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert result.stderr.startswith("assam: error:")


def test_json_core_v1(tmp_path):
    source, output = tmp_path / "p.assam", tmp_path / "p.json"
    source.write_bytes(b"entry:\r\n    const r1, 0x2A\r\n    halt\r\n")
    result = cli(
        "json",
        str(source),
        "--profile",
        "core",
        "--core-version",
        "1",
        "-o",
        str(output),
    )
    assert result.returncode == 0, result.stderr
    value = json.loads(output.read_text(encoding="utf-8"))
    assert value["profile"]["version"] == "1"
    assert value["labels"] == {"entry": 0}
    # v1印のIRはDraft/Fullの意味で実行・解析しない(Core VMはWP-B4)
    for command in (("run", "--json"), ("analyze", "--ir-json")):
        rejected = cli(command[0], str(output), command[1])
        assert rejected.returncode == 2
        assert "unsupported or incompatible" in rejected.stderr
        assert "Traceback" not in rejected.stderr


def test_json_core_v1_reports_every_diagnostic_as_json(tmp_path):
    source = tmp_path / "bad.assam"
    source.write_bytes(b"Halt\n\xff\n")
    result = cli("json", str(source), "--profile", "core", "--core-version", "1")
    assert result.returncode == 2
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert lines[0].startswith("assam: error:")
    diagnostics = [json.loads(line) for line in lines[1:]]
    assert [(d["code"], d["line"], d["column"]) for d in diagnostics] == [
        ("core.syntax.unknown_opcode", 1, 1),
        ("core.syntax.encoding", 2, 1),
    ]
    fields = {"code", "message", "line", "column", "source_line"}
    assert all(set(d) == fields and d["message"] for d in diagnostics)
    assert diagnostics[0]["source_line"] == "Halt"


# {"責務": "Draftの指定とDraft印のIRが移行案内つきで拒否されることを検査する", "処理": ["各指定を実行する", "終了コードと案内を確認する"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時ファイルを書く"], "エラー": ["不一致はAssertionError"]}
def test_draft_requests_are_rejected_with_a_migration_notice(tmp_path):
    draft = tmp_path / "draft.json"
    draft.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "instructions": [{"opcode": "Halt", "operands": []}],
                "labels": {},
                "profile": {
                    "name": "Assam Core",
                    "version": "draft",
                    "registry_schema_version": 2,
                },
            }
        ),
        encoding="utf-8",
    )
    for args in (
        ("json", "examples/sum.assam", "--profile", "core", "--core-version", "draft"),
        ("json", "examples/sum.assam", "--core-version", "draft"),
        ("run", "examples/sum.assam", "--profile", "core"),
        ("analyze", "examples/sum.assam", "--profile", "core"),
        ("run", str(draft), "--json"),
        ("analyze", str(draft), "--ir-json"),
        ("analyze", str(draft), "--ir-json", "--profile", "core-v1"),
    ):
        result = cli(*args)
        assert result.returncode == 2, args
        assert result.stdout == "", args
        assert result.stderr.startswith("assam: error:"), args
        assert "Traceback" not in result.stderr, args
        assert "assam core run" in result.stderr, args
        assert "analyze --profile core-v1" in result.stderr, args
        assert "does not run as Core v1 as is" in result.stderr, args
        assert "rewrite it in Core v1 syntax" in result.stderr, args
        assert "no automatic conversion" in result.stderr, args


# {"責務": "1以外の版と削除したコマンドが拒否されることを検査する", "処理": ["終了コードを確認する"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
def test_unknown_core_version_and_removed_commands_are_rejected():
    result = cli(
        "json", "examples/sum.assam", "--profile", "core", "--core-version", "2"
    )
    assert result.returncode == 2
    assert result.stderr.startswith("assam: error:")
    for command in (
        "check-target-coverage",
        "check-target-mappings",
        "check-target-matrix",
        "scaffold-target-coverage",
    ):
        removed = cli(command)
        assert removed.returncode == 2, command
        assert "invalid choice" in removed.stderr, command


def test_json_core_version_requires_the_core_profile():
    result = cli("json", "examples/sum.assam", "--core-version", "1")
    assert result.returncode == 2
    assert result.stderr.startswith("assam: error:")
