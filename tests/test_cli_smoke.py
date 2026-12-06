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


def test_json_draft_core_profile_is_still_accepted_until_q4():
    # Draftの出力はQ4（B6）が決まるまで残す（PRO-17）
    result = cli("json", "examples/sum.assam", "--profile", "core")
    assert result.returncode == 0, result.stderr
    assert '"version": "draft"' in result.stdout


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


def test_json_core_version_default_stays_draft():
    result = cli("json", "examples/sum.assam", "--profile", "core")
    assert json.loads(result.stdout)["profile"]["version"] == "draft"


def test_json_core_version_requires_the_core_profile():
    result = cli("json", "examples/sum.assam", "--core-version", "1")
    assert result.returncode == 2
    assert result.stderr.startswith("assam: error:")
