"""メモリ使用量の見積り(estimate_memory と assam core memory)のテスト。"""

import json
import subprocess
import sys
from pathlib import Path

from assam.core_memory import DEFAULT_MEMORY_BYTES, estimate_memory

ROOT = Path(__file__).resolve().parents[1]


def test_program_within_default_memory_fits(tmp_path):
    # 既定値4096に収まる例: r0基底のst64で終端は4000+8=4008。
    text = "const r1, 7\nst64 r1, r0, 4000\nhalt\n"
    result = estimate_memory(text)
    assert DEFAULT_MEMORY_BYTES == 4096
    assert result["memory_bytes"] == 4008
    assert result["fits"] is True
    assert result["exact"] is True

    source = tmp_path / "fits.core"
    source.write_text(text, encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", "memory", str(source)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["fits"] is True


def test_large_offset_does_not_fit_default_memory():
    # 既定値に収まらない例: 小さなプログラムでも大きいoffsetのstは範囲外になる。
    text = "const r1, 1\nst8 r1, r0, 100000\nhalt\n"
    result = estimate_memory(text)
    assert result["memory_bytes"] == 100001
    assert result["memory_bytes"] > DEFAULT_MEMORY_BYTES
    assert result["fits"] is False
