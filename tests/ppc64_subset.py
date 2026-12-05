"""PowerPC64(ビッグエンディアン)の命令の一部だけを符号化・実行する、テスト専用の最小エミュレータ。

対象は枠方式のPowerPC64表が出す命令だけ(整数演算・比較・分岐・ロード/ストア・反転命令)。
UnicornはPPC64を実行できないため、この小さな解釈器で表の論理をCoreVMと比べる。
未対応の命令・未定義の結果(0除数、MIN/-1のdivd等)は例外にして、表の欠陥を隠さない。

リポジトリの実行依存は増やさない(標準ライブラリのみ)。
"""

MASK64 = (1 << 64) - 1
MIN64 = 1 << 63

# 命令の番号(opcode)と拡張番号(XO)。X形式・XO形式はどちらも10bit(XO<<1)で符号化する
OP_ADDI, OP_ORI, OP_CMPDI, OP_X, OP_MD = 14, 24, 11, 31, 30
OP_B, OP_BC = 18, 16
OP_LOAD_D = {"lbz": 34, "lhz": 40, "lha": 42, "lwz": 32}
OP_STORE_D = {"stb": 38, "sth": 44, "stw": 36}
OP_DS = {"ld": (58, 0), "lwa": (58, 2), "std": (62, 0)}
XO = {
    "add": 266,
    "neg": 104,
    "mulld": 233,
    "mulhd": 73,
    "mulhdu": 9,
    "divd": 489,
    "divdu": 457,
    "and": 28,
    "or": 444,
    "xor": 316,
    "sld": 27,
    "srd": 539,
    "extsb": 954,
    "extsh": 922,
    "extsw": 986,
    "cmp": 0,
    "cmpl": 32,
    "ldbrx": 532,
    "lwbrx": 534,
    "lhbrx": 790,
    "stdbrx": 660,
    "stwbrx": 662,
    "sthbrx": 918,
}
MD_XO = {"rldicl": 0, "rldicr": 1}
BRANCH_COND = {"beq": (12, 2), "bne": (4, 2), "blt": (12, 0)}  # (BO, BI) for cr0


# {"責務": "下位bitsを符号付きの整数として読む", "処理": [], "引数": ["value: 整数", "bits: 幅(bit)"], "戻り値": ["符号付きの値"], "副作用": [], "エラー": []}
def sext(value: int, bits: int) -> int:
    # 下位bitsを符号付きとして解釈する
    value &= (1 << bits) - 1
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


# {"責務": "opcode 31のX形式・XO形式の命令語を作る", "処理": ["欄(RT/RS, RA, RB)を並べ、XO(10bit)を1bit左へずらす"], "引数": ["f21: RT/RS欄", "f16: RA欄", "f11: RB欄", "xo: 拡張番号"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def x_word(f21: int, f16: int, f11: int, xo: int) -> int:
    """opcode 31のX形式・XO形式を符号化する。f21・f16・f11はRT/RS・RA・RBの欄(番号)。"""
    return (OP_X << 26) | (f21 << 21) | (f16 << 16) | (f11 << 11) | (xo << 1)


# {"責務": "cmpl cr0, ra, rb(64bit比較)の命令語を作る", "処理": ["L=1を立て、XO=32を入れる"], "引数": ["ra", "rb"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def cmpl_word(ra: int, rb: int) -> int:
    """cmpl cr0, ra, rb(64bit、L=1)。cr0だけを使う。"""
    return (OP_X << 26) | (1 << 21) | (ra << 16) | (rb << 11) | (XO["cmpl"] << 1)


# {"責務": "cmpdi cr0, ra, si(64bit符号付き比較)の命令語を作る", "処理": ["L=1を立て、即値を下位16bitに入れる"], "引数": ["ra", "si"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def cmpdi_word(ra: int, si: int) -> int:
    """cmpdi cr0, ra, si(64bit、L=1)。"""
    return (OP_CMPDI << 26) | (1 << 21) | (ra << 16) | (si & 0xFFFF)


# {"責務": "D形式の命令語を作る", "処理": ["opcode・欄・即値(下位16bit)を並べる"], "引数": ["opc", "rt", "ra", "imm"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def d_word(opc: int, rt: int, ra: int, imm: int) -> int:
    """D形式(RAが0のときは値0)。"""
    return (opc << 26) | (rt << 21) | (ra << 16) | (imm & 0xFFFF)


# {"責務": "DS形式の命令語を作る(ld・lwa・std)", "処理": ["変位の下位2bitを拡張番号に使う"], "引数": ["opc", "rt", "ra", "disp: 4の倍数の変位", "xo: 0または2"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def ds_word(opc: int, rt: int, ra: int, disp: int, xo: int) -> int:
    """DS形式: 下位2bitは拡張番号、変位は4の倍数。"""
    return (opc << 26) | (rt << 21) | (ra << 16) | (disp & 0xFFFC) | xo


# {"責務": "MD形式(rldicl・rldicr)の命令語を作る", "処理": ["mbの6bitを並べ替える(mb[5]を最下位側に置く)"], "引数": ["xo: 0=rldicl,1=rldicr", "rs", "ra", "sh: 回転量", "mb: mbまたはme"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def md_word(xo: int, rs: int, ra: int, sh: int, mb: int) -> int:
    """MD形式: mbは「mb[5]を最下位側、mb[0:4]を上」に並べた6bit。"""
    field = ((mb & 31) << 1) | (mb >> 5)
    return (
        (OP_MD << 26)
        | (rs << 21)
        | (ra << 16)
        | ((sh & 31) << 11)
        | (field << 5)
        | (xo << 2)
        | ((sh >> 5) << 1)
    )


# {"責務": "相対分岐bの命令語を作る", "処理": ["変位を26bitに収め、下位2bitを0にする"], "引数": ["disp: 相対変位(byte)"], "戻り値": ["命令語"], "副作用": [], "エラー": ["変位が範囲外でも下位bitを切り捨てるだけ。範囲は呼び元が保証する"]}
def mtctr_word(rs: int) -> int:
    """mtctr rs(mtspr 9 の命令語)。SPR欄は2つの半分を入れ替えて置く。"""
    return (OP_X << 26) | (rs << 21) | (((9 & 31) << 5 | (9 >> 5)) << 11) | (467 << 1)


def bcctr_word(bo: int = 20, bi: int = 0) -> int:
    """bcctr(XL形式、LK=0)。BO=20は常に分岐する。"""
    return (19 << 26) | (bo << 21) | (bi << 16) | (528 << 1)


def b_word(disp: int) -> int:
    """b(相対・AA=LK=0)。"""
    return (OP_B << 26) | (disp & 0x3FFFFFC)


# {"責務": "相対条件分岐bcの命令語を作る", "処理": [], "引数": ["bo", "bi: cr0のbit(0=lt,1=gt,2=eq)", "disp: 相対変位(byte)"], "戻り値": ["命令語"], "副作用": [], "エラー": []}
def bc_word(bo: int, bi: int, disp: int) -> int:
    """bc(相対)。cr0のBIは0(lt)・1(gt)・2(eq)。"""
    return (OP_BC << 26) | (bo << 21) | (bi << 16) | (disp & 0xFFFC)


# {"責務": "64bit定数を作る固定9命令を返す", "処理": ["addi rt,0,0で0にし、16bitずつ rldicr 16 と ori を積む"], "引数": ["rt: 目的レジスタ", "value: 64bitの定数"], "戻り値": ["命令語9個のリスト"], "副作用": [], "エラー": ["長さは値によらず9で固定(2パスの番地計算に使う)"]}
def li64(rt: int, value: int) -> list[int]:
    """64bit定数を作る固定9命令(addi 0 → 16bitずつ rldicr 16 と ori)。"""
    words = [d_word(OP_ADDI, rt, 0, 0)]
    value &= MASK64
    for shift in (48, 32, 16, 0):
        words.append(
            md_word(MD_XO["rldicr"], rt, rt, 16, 47)
        )  # 16bit左へ(下位16bitを消す)
        words.append(d_word(OP_ORI, rt, rt, (value >> shift) & 0xFFFF))
    return words


# {"責務": "テスト専用の番地範囲つきメモリ", "処理": ["番地の範囲ごとにバイト列を持つ", "範囲外の読み書きは例外にする"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["範囲外アクセスを例外にし、表の境界検査の欠陥を隠さない"]}
class SubsetMemory:
    """番地の範囲ごとのバイト列。範囲外のアクセスは例外にする。"""

    # {"責務": "メモリを番地と大きさで作る", "処理": ["範囲ごとに0で埋めたバイト列を作る"], "引数": ["segments: 番地→大きさ"], "戻り値": [], "副作用": ["メモリの生成"], "エラー": []}
    def __init__(self, segments: dict[int, int]):
        self.segments = {base: bytearray(size) for base, size in segments.items()}

    # {"責務": "アクセスが収まる範囲と、その中の位置を探す", "処理": [], "引数": ["address", "size"], "戻り値": ["(バイト列, 範囲内の位置)"], "副作用": [], "エラー": ["どの範囲にも収まらない場合はMemoryError"]}
    def _locate(self, address: int, size: int) -> tuple[bytearray, int]:
        for base, data in self.segments.items():
            if base <= address and address + size <= base + len(data):
                return data, address - base
        raise MemoryError(f"unmapped access {address:#x}+{size}")

    # {"責務": "指定の番地から、バイト列を読む", "処理": [], "引数": ["address", "size"], "戻り値": ["読んだバイト列"], "副作用": [], "エラー": ["範囲外はMemoryError"]}
    def read(self, address: int, size: int) -> bytes:
        data, offset = self._locate(address, size)
        return bytes(data[offset : offset + size])

    # {"責務": "指定の番地へ、バイト列を書く", "処理": [], "引数": ["address", "value"], "戻り値": [], "副作用": ["メモリの書き込み"], "エラー": ["範囲外はMemoryError"]}
    def write(self, address: int, value: bytes) -> None:
        data, offset = self._locate(address, len(value))
        data[offset : offset + len(value)] = value


# {"責務": "PowerPC64の命令の一部だけを実行する、テスト専用の解釈器", "処理": ["gpr(32本)とcr0(lt・gt・eq)を持つ", "命令の番号(opcode)と拡張番号で振り分ける"], "引数": [], "戻り値": [], "副作用": ["レジスタ・メモリの書き換え"], "エラー": ["未対応の命令・未定義の結果は例外"]}
class SubsetCpu:
    """命令の一部だけを実行する。cr0だけを持つ(表はcr0しか使わない)。"""

    # {"責務": "解釈器を作る", "処理": ["汎用レジスタを0にし、cr0を全て偽にする"], "引数": ["memory: 実行に使うメモリ"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, memory: SubsetMemory):
        self.memory = memory
        self.gpr = [0] * 32
        self.cr0 = (False, False, False)  # (lt, gt, eq)
        self.ctr = 0  # mtctr・bcctrで使う

    # {"責務": "startから命令を実行し、stopの番地に来たら止める", "処理": ["番地を進めながらstepを繰り返す"], "引数": ["start", "stop: 止める番地", "max_steps: 上限"], "戻り値": [], "副作用": ["レジスタ・メモリを更新"], "エラー": ["上限を超えたらRuntimeError"]}
    def run(self, start: int, stop: int, max_steps: int = 100_000) -> None:
        pc = start
        for _ in range(max_steps):
            if pc == stop:
                return
            pc = self.step(pc, int.from_bytes(self.memory.read(pc, 4), "big"))
        raise RuntimeError("step limit reached")

    # {"責務": "D形式・DS形式のRAの値を読む(0は値0)", "処理": [], "引数": ["ra: レジスタ番号"], "戻り値": ["値"], "副作用": [], "エラー": []}
    def _base(self, ra: int) -> int:
        # D形式・DS形式のRAは0のとき値0(リテラル)
        return 0 if ra == 0 else self.gpr[ra]

    # {"責務": "aとbを比べて、cr0を更新する", "処理": [], "引数": ["a", "b", "signed: 符号付きか"], "戻り値": [], "副作用": ["cr0を更新"], "エラー": []}
    def _set_cr0(self, a: int, b: int, signed: bool) -> None:
        if signed:
            a, b = sext(a, 64), sext(b, 64)
        self.cr0 = (a < b, a > b, a == b)

    # {"責務": "cr0のbitを返す", "処理": [], "引数": ["bi: 0=lt,1=gt,2=eq"], "戻り値": ["真偽"], "副作用": [], "エラー": []}
    def _cr_bit(self, bi: int) -> bool:
        return self.cr0[bi]

    # {"責務": "命令1つを実行し、次の番地を返す", "処理": ["opcodeで振り分ける", "分岐は次の番地を、それ以外は+4を返す"], "引数": ["pc", "word: 命令語"], "戻り値": ["次の番地"], "副作用": ["レジスタ・メモリを更新"], "エラー": ["未対応の命令は例外"]}
    def step(self, pc: int, word: int) -> int:
        opc = word >> 26
        rt, ra, rb = (word >> 21) & 31, (word >> 16) & 31, (word >> 11) & 31
        g = self.gpr
        if opc == OP_ADDI:
            g[rt] = (self._base(ra) + sext(word, 16)) & MASK64
        elif opc == OP_ORI:
            g[ra] = g[rt] | (word & 0xFFFF)
        elif opc == OP_CMPDI:
            self._check_l(word)
            self._set_cr0(g[ra], sext(word, 16) & MASK64, signed=True)
        elif opc == OP_X:
            self._x(word, rt, ra, rb)
        elif opc == OP_MD:
            self._md(word, rt, ra)
        elif opc == OP_B:
            return pc + sext(word & 0x3FFFFFC, 26)
        elif opc == 19:  # XL形式: bcctr(BO=20だけを扱う)
            if (word >> 1) & 0x3FF != 528 or (word >> 21) & 31 != 20:
                raise ValueError("unsupported XL-form instruction")
            return self.ctr & ~3
        elif opc == OP_BC:
            bo, bi = (word >> 21) & 31, (word >> 16) & 31
            taken = (
                self._cr_bit(bi)
                if bo == 12
                else (not self._cr_bit(bi) if bo == 4 else None)
            )
            if taken is None:
                raise ValueError(f"unsupported BO {bo}")
            return pc + sext(word & 0xFFFC, 16) if taken else pc + 4
        elif opc in (34, 40, 42, 32):  # lbz lhz lha lwz
            self._load(
                rt,
                self._base(ra) + sext(word, 16),
                {34: 1, 40: 2, 42: 2, 32: 4}[opc],
                opc == 42,
            )
        elif opc in (38, 44, 36):  # stb sth stw(D形式)
            size = {38: 1, 44: 2, 36: 4}[opc]
            self._store(rt, self._base(ra) + sext(word, 16), size)
        elif opc == 58 or opc == 62:  # ld lwa(DS, xo=0/2) と std(xo=0)
            xo2 = word & 3
            address = self._base(ra) + sext(word & 0xFFFC, 16)
            if opc == 58 and xo2 == 0:
                self._load(rt, address, 8, False)
            elif opc == 58 and xo2 == 2:
                self._load(rt, address, 4, True)
            elif opc == 62 and xo2 == 0:
                self._store(rt, address, 8)
            else:
                raise ValueError(f"unsupported DS form {word:#010x}")
        else:
            raise ValueError(f"unsupported instruction {word:#010x}")
        return pc + 4

    # {"責務": "比較命令のLが1(64bit)かを検査する", "処理": [], "引数": ["word"], "戻り値": [], "副作用": [], "エラー": ["32bit比較は例外"]}
    def _check_l(self, word: int) -> None:
        # 比較はL=1(64bit)だけを使う
        if not (word >> 21) & 1:
            raise ValueError("32bit compare is not part of the subset")

    # {"責務": "opcode 31の命令を、命令の族ごとに実行する", "処理": ["欄の役割は族で決まる(比較・反転読み書き・算術・論理・符号拡張)"], "引数": ["word", "f21: RT/RS欄", "f16: RA欄", "f11: RB欄"], "戻り値": [], "副作用": ["レジスタ・メモリを更新"], "エラー": ["未対応の拡張番号は例外"]}
    def _x(self, word: int, f21: int, f16: int, f11: int) -> None:
        # opcode 31。f21・f16・f11はビット位置の欄(RT/RS、RA、RB)。欄の役割は命令の族で決まる
        g = self.gpr
        xo = (word >> 1) & 0x3FF
        if xo == 467:  # mtspr: SPRが9(CTR)だけを扱う
            raw = (word >> 11) & 0x3FF
            if ((raw & 31) << 5 | (raw >> 5)) != 9:
                raise ValueError("only mtctr is part of the subset")
            self.ctr = g[f21]
            return
        if xo in (XO["cmp"], XO["cmpl"]):  # cmp・cmpl(RA・RBを比べる)
            self._check_l(word)
            self._set_cr0(g[f16], g[f11], signed=(xo == XO["cmp"]))
        elif xo in (
            XO["ldbrx"],
            XO["lwbrx"],
            XO["lhbrx"],
        ):  # RT ← 反転して読む(EA = (RA|0)+RB)
            size = {XO["ldbrx"]: 8, XO["lwbrx"]: 4, XO["lhbrx"]: 2}[xo]
            self._load(f21, self._base(f16) + g[f11], size, False, reversed_order=True)
        elif xo in (XO["stdbrx"], XO["stwbrx"], XO["sthbrx"]):  # RS を反転して書く
            size = {XO["stdbrx"]: 8, XO["stwbrx"]: 4, XO["sthbrx"]: 2}[xo]
            self._store(f21, self._base(f16) + g[f11], size, reversed_order=True)
        elif xo in (
            XO["add"],
            XO["neg"],
            XO["mulld"],
            XO["mulhd"],
            XO["mulhdu"],
            XO["divd"],
            XO["divdu"],
        ):
            # 算術: RT(f21) ← RA(f16) op RB(f11)。neg は RB を使わない
            g[f21] = self._arith(xo, g[f16], g[f11]) & MASK64
        elif xo in (XO["and"], XO["or"], XO["xor"], XO["sld"], XO["srd"]):
            # 論理・シフト: RA(f16) ← RS(f21) op RB(f11)
            g[f16] = self._logic(xo, g[f21], g[f11]) & MASK64
        elif xo in (
            XO["extsb"],
            XO["extsh"],
            XO["extsw"],
        ):  # RA(f16) ← 符号拡張したRS(f21)
            size = {XO["extsb"]: 8, XO["extsh"]: 16, XO["extsw"]: 32}[xo]
            g[f16] = sext(g[f21], size) & MASK64
        else:
            raise ValueError(f"unsupported X/XO instruction xo={xo}")

    # {"責務": "算術命令の結果を返す", "処理": ["addとnegは加減、乗算は上位・下位、除算は符号付きと無符号"], "引数": ["xo", "a", "b"], "戻り値": ["結果(64bitで切る前)"], "副作用": [], "エラー": ["divdu・divdの0除数などは例外"]}
    def _arith(self, xo: int, a: int, b: int) -> int:
        if xo == XO["add"]:
            return a + b
        if xo == XO["neg"]:
            return -a
        if xo == XO["mulld"]:
            return sext(a, 64) * sext(b, 64)
        if xo == XO["mulhd"]:
            return (sext(a, 64) * sext(b, 64)) >> 64
        if xo == XO["mulhdu"]:
            return (a * b) >> 64
        if xo == XO["divd"]:
            return self._divide_signed(sext(a, 64), sext(b, 64))
        if b == 0:  # divdu: 0除数は未定義(表は必ず先に検査する)
            raise ZeroDivisionError("divdu by zero is undefined")
        return a // b

    # {"責務": "論理・シフト命令の結果を返す", "処理": ["シフト量は下位6bit。値64のbitが立つと0"], "引数": ["xo", "a", "b"], "戻り値": ["結果"], "副作用": [], "エラー": []}
    def _logic(self, xo: int, a: int, b: int) -> int:
        if xo == XO["and"]:
            return a & b
        if xo == XO["or"]:
            return a | b
        if xo == XO["xor"]:
            return a ^ b
        # シフト量は下位6bit。rbの第6bit(値64)が立つと結果は0
        if (b >> 6) & 1:
            return 0
        return a << (b & 63) if xo == XO["sld"] else a >> (b & 63)

    # {"責務": "符号付きの0捨て除算を行う", "処理": ["絶対値で割り、符号を後で付ける"], "引数": ["a", "b"], "戻り値": ["商"], "副作用": [], "エラー": ["0除数とMIN/-1は未定義として例外"]}
    def _divide_signed(self, a: int, b: int) -> int:
        if b == 0 or (a == -MIN64 and b == -1):
            raise ZeroDivisionError("divd result is undefined")
        quotient = abs(a) // abs(b)
        return quotient if (a < 0) == (b < 0) else -quotient

    # {"責務": "rldiclまたはrldicrを実行する", "処理": ["回転量とmbまたはmeを取り出し、マスクで残す"], "引数": ["word", "rs", "ra"], "戻り値": [], "副作用": ["RAを更新"], "エラー": ["未対応の拡張番号は例外"]}
    def _md(self, word: int, rs: int, ra: int) -> None:
        sh = ((word >> 11) & 31) | (((word >> 1) & 1) << 5)
        field = (word >> 5) & 0x3F
        mb = ((field & 1) << 5) | (field >> 1)
        xo3 = (word >> 2) & 7
        value = self.gpr[rs]
        rotated = ((value << sh) | (value >> (64 - sh))) & MASK64 if sh else value
        if xo3 == MD_XO["rldicl"]:  # mbから下位側を残す(IBM番号のmbは上位からの番号)
            mask = (1 << (64 - mb)) - 1
        elif xo3 == MD_XO["rldicr"]:  # meまでを残す
            mask = MASK64 ^ ((1 << (63 - mb)) - 1)
        else:
            raise ValueError(f"unsupported MD form xo={xo3}")
        self.gpr[ra] = rotated & mask

    # {"責務": "メモリから読み、レジスタへ入れる", "処理": ["ビッグエンディアン(通常)かリトルエンディアン(反転)で読む", "符号付きなら符号拡張する"], "引数": ["reg", "address", "size", "signed", "reversed_order"], "戻り値": [], "副作用": ["レジスタを更新"], "エラー": []}
    def _load(
        self,
        reg: int,
        address: int,
        size: int,
        signed: bool,
        reversed_order: bool = False,
    ) -> None:
        raw = self.memory.read(address & MASK64, size)
        value = int.from_bytes(raw, "little" if reversed_order else "big")
        if signed:
            value = sext(value, size * 8) & MASK64
        self.gpr[reg] = value

    # {"責務": "レジスタの下位のバイトを、メモリへ書く", "処理": ["ビッグエンディアン(通常)かリトルエンディアン(反転)で書く"], "引数": ["reg", "address", "size", "reversed_order"], "戻り値": [], "副作用": ["メモリを更新"], "エラー": []}
    def _store(
        self, reg: int, address: int, size: int, reversed_order: bool = False
    ) -> None:
        value = self.gpr[reg] & ((1 << (size * 8)) - 1)
        self.memory.write(
            address & MASK64,
            value.to_bytes(size, "little" if reversed_order else "big"),
        )
