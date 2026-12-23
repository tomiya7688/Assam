"""Core v1のゲストメモリ(byte配列、範囲検査、初期segment)。"""

from __future__ import annotations

import hashlib

from .core_trap import CoreTrap
from .ir import Register

ADDRESS_LIMIT = 2**64
DEFAULT_MEMORY_BYTES = 4096

# 見積りの式の根拠(estimate_memory)。
# - 既定値は DEFAULT_MEMORY_BYTES(CoreVMの既定のmemory_bytes)。
# - 初期データ: Core v1のテキストにはデータ領域の構文がなく、CLIはテキストだけから
#   実行するため、ロードされるデータは0バイトとする。
# - 静的に決まる有効アドレス: ld*/st* の基底レジスタがr0のとき、有効アドレスは
#   (0 + offset) mod 2^64 で、VMと同じ式で求まる。アクセス幅を足した終端の最大が
#   memory_bytes(メモリの単位であるバイト数)の上限になる。
# - 基底がr0以外のアクセス: 実行時の値に依存するため、テキストだけでは上限を決めない。
#   数えるだけにして exact=False にし、fits は証明できた時だけ True とする。


# {"責務": "ゲストメモリのbyte列を保持し、範囲検査つきで読み書きする", "フィールド": ["size: memory_bytes", "data: byte配列(ゼロ初期化)"], "副作用": ["write時にdataを書き換える"], "エラー": ["segment不正はValueError(load時)、範囲外はCoreTrap"], "補足": "有効アドレスの計算はVMが行い、ここは[ea, ea+w)の検査だけを行う"}
class CoreMemory:
    # {"責務": "メモリを初期化し、初期segmentを配置する", "処理": ["サイズ検査", "ゼロ初期化", "segmentの形式・範囲・重なりを検査して配置"], "引数": ["size: memory_bytes(0以上の整数)", "segments: [{offset:int, hex:str}]の列"], "戻り値": [], "副作用": [], "エラー": ["不正な値・範囲外・重複でValueError(core.load.*の診断コード付き)"]}
    def __init__(self, size: int = DEFAULT_MEMORY_BYTES, segments=()) -> None:
        if type(size) is not int or size < 0:
            raise ValueError("memory_bytes must be a non-negative integer")
        self.size = size
        self.data = bytearray(size)
        self._place(segments)

    # {"責務": "初期segmentを検査して配置する", "処理": ["各segmentの型・16進を検査", "offset+長さがmemory_bytesを超えないか検査", "互いに重ならないか検査", "バイト列を配置"], "引数": ["segments: segmentの列"], "戻り値": [], "副作用": ["dataを書き換える"], "エラー": ["不正でValueError(core.load.segment_*)"]}
    def _place(self, segments) -> None:
        spans = []
        for item in segments:
            if not isinstance(item, dict) or set(item) != {"offset", "hex"}:
                raise ValueError(
                    "core.load.segment: segment must contain offset and hex"
                )
            offset, text = item["offset"], item["hex"]
            if type(offset) is not int or offset < 0 or not isinstance(text, str):
                raise ValueError("core.load.segment: bad offset or hex")
            try:
                payload = bytes.fromhex(text)
            except ValueError as exc:
                raise ValueError(f"core.load.segment: bad hex: {exc}") from exc
            end = offset + len(payload)
            if end > self.size:
                raise ValueError(
                    f"core.load.segment_out_of_range: [{offset}, {end}) exceeds {self.size}"
                )
            for start2, end2 in spans:
                if offset < end2 and start2 < end:
                    raise ValueError(
                        f"core.load.segment_overlap: [{offset}, {end}) overlaps [{start2}, {end2})"
                    )
            spans.append((offset, end))
            self.data[offset:end] = payload

    # {"責務": "[ea, ea+width)が範囲内か検査する", "処理": ["加算の折返しを検出", "memory_bytesとの比較"], "引数": ["ea: 有効アドレス(0〜2^64-1)", "width: アクセス幅(byte)", "pc: trapする命令のindex"], "戻り値": [], "副作用": [], "エラー": ["範囲外・折返しでCoreTrap(memory_out_of_range)"]}
    def check(self, ea: int, width: int, pc: int) -> None:
        end = ea + width
        if end > ADDRESS_LIMIT or end > self.size:
            raise CoreTrap("memory_out_of_range", address=str(ea), width=width)

    # {"責務": "リトルエンディアンで値を読む(符号拡張は呼出し側)", "処理": ["範囲検査済みのバイトを整数化"], "引数": ["ea: 有効アドレス", "width: 幅"], "戻り値": ["符号なし整数"], "副作用": [], "エラー": ["範囲外はCoreTrap"]}
    def read(self, ea: int, width: int, pc: int) -> int:
        self.check(ea, width, pc)
        return int.from_bytes(self.data[ea : ea + width], "little")

    # {"責務": "リトルエンディアンで値を書く", "処理": ["範囲検査", "下位widthバイトを書く"], "引数": ["ea: 有効アドレス", "width: 幅", "value: 書く値(下位widthバイトを使う)", "pc: trapする命令のindex"], "戻り値": [], "副作用": ["dataを書き換える"], "エラー": ["範囲外はCoreTrap(書き換えない)"]}
    def write(self, ea: int, width: int, value: int, pc: int) -> None:
        self.check(ea, width, pc)
        self.data[ea : ea + width] = (value & ((1 << (8 * width)) - 1)).to_bytes(
            width, "little"
        )

    # {"責務": "メモリ全体のSHA-256を16進で返す", "処理": ["dataのバイト列を全体ハッシュ"], "引数": [], "戻り値": ["64桁の16進文字列"], "副作用": [], "エラー": []}
    def sha256(self) -> str:
        return hashlib.sha256(bytes(self.data)).hexdigest()


# {"責務": "Core v1プログラムが既定メモリに収まるかを、テキストから見積もる", "処理": ["テキストを解析する", "ld*/st*の命令を数える", "基底がr0のアクセスは有効アドレスと幅から終端を求め最大を取る", "基底がr0以外のアクセスはdynamic_accessesに数える", "収まりはexactかつ終端最大が既定値以下の時だけTrue"], "引数": ["program_text: Core v1のテキスト(bytesまたはstr)"], "戻り値": ["{memory_bytes: int(静的に分かる終端の最大、単位はバイト),fits: bool(既定メモリに収まると証明できた時だけTrue), exact: bool(全アクセスが静的に決まる時True), dynamic_accesses: int(基底がr0以外のアクセス数), default_memory_bytes: int}"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def estimate_memory(program_text) -> dict:
    # 循環importを避けるため、解析器とVMの幅表は呼び出し時に読む。
    from .core_tools import parse
    from .core_vm import _LOAD_WIDTH, _STORE_WIDTH

    widths = {name: width for name, (width, _) in _LOAD_WIDTH.items()}
    widths.update(_STORE_WIDTH)
    program = parse(program_text)
    memory_bytes = 0
    dynamic_accesses = 0
    for instruction in program.instructions:
        width = widths.get(instruction.opcode)
        if width is None:
            continue
        base = instruction.operands[1]
        offset = instruction.operands[2].value
        if not (isinstance(base, Register) and base.index == 0):
            dynamic_accesses += 1
            continue
        # VMの有効アドレスと同じ式(基底は0)。
        end = (offset % ADDRESS_LIMIT) + width
        memory_bytes = max(memory_bytes, end)
    exact = dynamic_accesses == 0
    return {
        "memory_bytes": memory_bytes,
        "fits": exact and memory_bytes <= DEFAULT_MEMORY_BYTES,
        "exact": exact,
        "dynamic_accesses": dynamic_accesses,
        "default_memory_bytes": DEFAULT_MEMORY_BYTES,
    }
