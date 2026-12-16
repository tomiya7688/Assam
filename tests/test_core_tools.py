"""Core v1の開発者向けツール（assam/core_tools.py と `assam core` コマンド）のテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from assam import core_tools
from assam.core_syntax_error import CoreSyntaxError

ROOT = Path(__file__).resolve().parents[1]

COUNTDOWN = (
    "entry:\n    const r1, 3\n    const r2, 1\n    const r3, -1\n"
    "loop:\n    brz r1, done\n    add r1, r1, r3\n    jal r31, loop\n"
    "done:\n    halt\n"
)


# {
#   "責務": "assam core CLIを子プロセスで実行し、結果を返すテスト用ヘルパー",
#   "処理": "PYTHONUTF8=1 と PYTHONIOENCODING=utf-8 を子プロセスの環境に加えて実行する。Windowsのパイプ出力では CLI がロケール（cp932）で書くため、子が UTF-8 で書くように強制する",
#   "引数": {"args": "`core` 以降に渡すサブコマンドと引数（可変長）"},
#   "戻り値": "subprocess.CompletedProcess[str]（stdout/stderrはUTF-8としてデコード済み）"
# }
def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )


def test_check_counts_instructions_and_labels():
    assert core_tools.check(COUNTDOWN) == {"ok": True, "instructions": 7, "labels": 3}


def test_check_rejects_derived_names_in_core_text():
    with pytest.raises(CoreSyntaxError):
        core_tools.check("beq r1, r2, end\nend:\n    halt\n")


def test_format_is_idempotent_and_spelling_round_trips():
    once = core_tools.format_text(COUNTDOWN)
    assert core_tools.format_text(once) == once
    full = core_tools.format_text(COUNTDOWN, spelling="full")
    assert "const r1" not in full and "addition" in full
    assert core_tools.format_text(full, spelling="short", input_spelling="full") == once


def test_run_observes_a_halted_program():
    observation = core_tools.run(COUNTDOWN)
    assert observation["status"] == "halted"
    assert observation["registers"][1] == "0"


def test_run_reports_a_step_limit_without_error():
    observation = core_tools.run(COUNTDOWN, max_steps=2)
    assert observation["status"] == "limit"


def test_trace_lists_each_executed_pc():
    events = core_tools.trace("    const r1, 1\n    halt\n")
    assert [(e["pc"], e["opcode"]) for e in events[:2]] == [(0, "const"), (1, "halt")]
    assert events[-1] == {"status": "halted"}


def test_trace_records_a_trap_with_its_pc():
    events = core_tools.trace("    const r1, 0\n    divu r2, r1, r1\n")
    assert events[-1]["status"] == "trapped"
    assert events[-1]["trap"]["kind"] == "div_by_zero"
    assert events[-1]["trap"]["pc"] == 1


def test_stats_counts_mnemonics_and_basis_usage():
    stats = core_tools.stats(COUNTDOWN)
    assert stats["mnemonics"] == {"add": 1, "brz": 1, "const": 3, "halt": 1, "jal": 1}
    assert stats["basis_total"] == 29
    assert stats["basis_used"] == 5
    assert "mul" in stats["basis_unused"]


def test_lint_reports_an_unused_label():
    warnings = core_tools.lint("a:\n    halt\nb:\n    halt\n")
    assert {"code": "lint.unused_label", "line": 4, "label": "b"} in warnings


def test_lint_reports_unreachable_code_after_halt_without_label():
    warnings = core_tools.lint("    halt\n    const r1, 1\n")
    assert [w["code"] for w in warnings] == ["lint.unreachable"]
    assert warnings[0]["line"] == 2


def test_lint_does_not_flag_a_labelled_instruction_after_halt():
    codes = [w["code"] for w in core_tools.lint("    halt\nhere:\n    jal r31, here\n")]
    assert "lint.unreachable" not in codes


def test_symbols_are_listed_in_index_order():
    assert core_tools.symbols(COUNTDOWN) == [
        {"label": "entry", "index": 0, "instruction_line": 2},
        {"label": "loop", "index": 3, "instruction_line": 6},
        {"label": "done", "index": 6, "instruction_line": 10},
    ]


def test_basis_lists_all_29_instructions_with_operand_kinds():
    rows = core_tools.basis()
    assert len(rows) == 29
    by_name = {row["mnemonic"]: row for row in rows}
    assert [o["kind"] for o in by_name["brz"]["operands"]] == ["register", "symbol"]


def test_explain_covers_diagnostics_and_lint_and_rejects_unknown():
    assert core_tools.explain("core.syntax.unknown_opcode")
    assert core_tools.explain("lint.unreachable")
    assert core_tools.explain("core.syntax.nope") is None


def test_diff_is_empty_for_equivalent_text_and_shows_changes():
    assert core_tools.diff("halt\n", "halt\n") == ""
    changed = core_tools.diff("    halt\n", "    const r1, 1\n    halt\n")
    assert "+    const r1, 1" in changed


def test_cli_check_and_run_emit_json(tmp_path):
    source = tmp_path / "countdown.core"
    source.write_text(COUNTDOWN, encoding="utf-8")
    checked = cli("check", str(source))
    assert checked.returncode == 0, checked.stderr
    assert json.loads(checked.stdout)["instructions"] == 7
    ran = cli("run", str(source), "--max-steps", "100")
    assert json.loads(ran.stdout)["status"] == "halted"


def test_cli_lint_strict_exit_code(tmp_path):
    source = tmp_path / "dead.core"
    source.write_text("    halt\n    const r1, 1\n", encoding="utf-8")
    assert cli("lint", str(source)).returncode == 0
    assert cli("lint", str(source), "--strict").returncode == 1


def test_cli_syntax_error_is_a_diagnostic_not_a_traceback(tmp_path):
    source = tmp_path / "bad.core"
    source.write_text("beq r1, r2, x\nx:\n    halt\n", encoding="utf-8")
    result = cli("check", str(source))
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


def test_cli_explain_and_basis_work_without_files():
    assert cli("explain", "lint.unused_label").returncode == 0
    assert cli("explain", "nope").returncode == 2
    assert len(cli("basis").stdout.splitlines()) == 29


def test_count_by_category_puts_every_basis_instruction_in_a_category():
    names = [row["mnemonic"] for row in core_tools.basis()]
    counts = core_tools.count_by_category({name: 1 for name in names})
    assert counts["other"] == 0
    assert sum(counts.values()) == 29


def test_basis_markdown_is_a_table_of_29_rows():
    lines = core_tools.basis_markdown().splitlines()
    assert lines[0].startswith("| 命令")
    assert len(lines) == 2 + 29


def test_unused_symbols_keeps_only_unreferenced_labels():
    source = "a:\n    jal r31, a\nb:\n    halt\n"
    assert [s["label"] for s in core_tools.unused_symbols(source)] == ["b"]


def test_diff_can_ignore_label_names():
    before = "x:\n    halt\n"
    after = "y:\n    halt\n"
    assert core_tools.diff(before, after) != ""
    assert core_tools.diff(before, after, ignore_labels=True) == ""


def test_is_formatted_detects_non_canonical_text():
    assert core_tools.is_formatted(core_tools.format_text(COUNTDOWN))
    assert not core_tools.is_formatted("const r1,   3\n")


def test_cli_fmt_check_exit_codes(tmp_path):
    canonical = tmp_path / "ok.core"
    # canonical textの改行はLF。Windowsの既定のCRLF変換を避ける
    canonical.write_text(
        core_tools.format_text(COUNTDOWN), encoding="utf-8", newline="\n"
    )
    assert cli("fmt", str(canonical), "--check").returncode == 0
    loose = tmp_path / "loose.core"
    loose.write_text("const r1,   3\n", encoding="utf-8")
    assert cli("fmt", str(loose), "--check").returncode == 1


def test_cli_check_json_diagnostics_lists_every_error(tmp_path):
    source = tmp_path / "bad.core"
    source.write_text("beq r1, r2, x\nnope\n", encoding="utf-8")
    result = cli("check", str(source), "--json-diagnostics")
    assert result.returncode == 2
    codes = [item["code"] for item in json.loads(result.stdout)]
    assert "core.syntax.unknown_opcode" in codes


def test_cli_run_writes_trace_file(tmp_path):
    source = tmp_path / "p.core"
    source.write_text("    const r1, 1\n    halt\n", encoding="utf-8")
    trace_path = tmp_path / "trace.json"
    result = cli("run", str(source), "--trace-file", str(trace_path))
    assert result.returncode == 0, result.stderr
    assert json.loads(trace_path.read_text(encoding="utf-8"))[-1] == {
        "status": "halted"
    }


def test_cli_stats_by_category_and_symbols_unused(tmp_path):
    source = tmp_path / "p.core"
    source.write_text("a:\n    const r1, 1\n    halt\n", encoding="utf-8")
    stats = json.loads(cli("stats", str(source), "--by-category").stdout)
    assert stats["by_category"]["arithmetic"] == 1
    assert stats["by_category"]["control"] == 1
    unused = json.loads(cli("symbols", str(source), "--unused").stdout)
    assert [item["label"] for item in unused] == ["a"]


def test_cli_explain_all_and_basis_markdown():
    listed = cli("explain", "--all").stdout.splitlines()
    assert any(line.startswith("lint.unreachable") for line in listed)
    assert cli("explain").returncode == 2
    assert cli("basis", "--format", "markdown").stdout.count("\n") >= 31


def test_run_with_vm_exposes_registers_and_memory():
    observation, vm = core_tools.run_with_vm(
        "    const r1, 65\n    st8 r1, r0, 0\n    halt\n"
    )
    assert observation["status"] == "halted"
    assert core_tools.register_values(vm)[1] == {"register": 1, "value": 65}
    assert core_tools.memory_hexdump(vm, 0, 4) == ["00000000: 41 00 00 00"]


def test_memory_hexdump_rejects_an_out_of_range_request():
    _, vm = core_tools.run_with_vm("    halt\n", memory_bytes=16)
    with pytest.raises(ValueError):
        core_tools.memory_hexdump(vm, 12, 8)


def test_step_state_stops_after_n_instructions():
    state = core_tools.step_state("    const r1, 1\n    const r2, 2\n    halt\n", 2)
    assert state["status"] == "running"
    assert state["registers"][2] == "2"
    assert core_tools.step_state("    halt\n", 5)["status"] == "halted"


def test_compact_observation_keeps_the_fixed_key_order():
    compact = core_tools.compact_observation(
        {"trap": {}, "status": "halted", "registers": [], "memory_sha256": "x"}
    )
    assert list(compact) == ["status", "registers", "memory_sha256", "trap"]
