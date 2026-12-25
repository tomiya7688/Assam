# ランタイムhelper契約（hcallの呼出規約と適合性検証）

言語: 日本語 | [English](../../en/design/runtime-helper-contract.md)

対象Issue: #64（#3・#4の後続）。決定: PRO-47〜PRO-51（[決定ログ](決定ログ.md)）。

## 0. 要約

- **目的**: Core v1の`hcall imm`が呼ぶ登録済みhelperについて、番号・版・引数・戻り値・clobber・メモリ効果・失敗時の状態を定める。最小の登録helperを参照VMと必須3ISA（x86-64・ARM64・RISC-V）で検証する計画を書く。
- **状態**: 採用・実装済み。実装者（Claude）が2026-12-15に設計を承認し、決定ログに記録した（PRO-47〜PRO-51）。§11の作業単位（H1〜H4）は実装した。未決はQ15・Q17（§10）。案の比較は §12。
- **最終確認日**: 2026-12-24
- **関連**: [Core意味論 §5](Core意味論.md)（`hcall`の定義）、[ターゲット変換](ターゲット変換.md)（`abi_helper`）、[レジストリとconformance](レジストリとconformance.md)（corpus形式）、[実装計画](実装計画.md)。

Coreには高水準の意味論を追加しない。checked演算・limb演算・割当てなどはlowering（[Core意味論 §4](Core意味論.md)）か、登録helperの意味として扱う。Core v1の命令集合・trap種別は変えない。

## 1. 責務境界

| 項目                                     | 担当                                                                    | 本書の節 |
| ---------------------------------------- | ----------------------------------------------------------------------- | -------- |
| helperが何をするか（意味）               | 登録表の各エントリ。Bitlang Lowの意味定義は将来の登録で取り込む（§2）   | §2, §10  |
| 番号空間・版・登録の集合                 | Assam（登録表。実行インスタンスのパラメータ）                           | §2       |
| 呼出規約（引数・結果・clobber・status）  | 本書（Assam Core/ABI）                                                  | §3       |
| 失敗時の扱い（trapにするか）             | 本書（helperはtrapしない。lowering が`trap`へ変える）                    | §4       |
| limb・descriptor・identity・zero-payload | Bitlang backend。Coreとhelperはアドレスとバイト列だけを見る              | §5       |
| 命令のtrap判定と副作用の順序             | Core（PRO-13。trap判定の後にだけcommitする）                            | §4       |
| ターゲットでの写像                       | ISA adapter（[§8](#8-ターゲットでの写像提案)、実装は H3）                 | §8       |

## 2. 番号・版・登録

- **番号**: `hcall imm`の`imm`は`[0, 2^32-1]`の符号なし32bit（[Core意味論 §4](Core意味論.md)の即値範囲）。
- **版**: 登録エントリは不変である。契約（引数・結果・clobber・メモリ効果・status）を変えるときは、**新しい番号**を割り当てる。番号に版を埋め込まないため、`hcall`の符号化は変わらない。
- **登録集合**: 実行インスタンスの入力`helpers`（登録された番号の一覧）で与える。Core v1の基底には登録helperを含めない。`helpers`が空なら、すべての`hcall`は`unknown_helper`のtrapになる（現行の動作と同じ。PRO-13・PRO-43）。
- **適合ケースの`environment.helpers`**: H2で受理する。公開スキーマ（`conformance-case-v1.schema.json`）に省略可能なキーとして追加した（Q18、§7.3）。ローダーとスキーマは同じ範囲（Core実行ケースだけ。番号は`[0, 2^32-1]`の一意な整数）を受理する。登録集合はCore VMの引数として渡す。
- **試験用の予約範囲**: `0xFFFF0000`〜`0xFFFFFFFF`は適合性検証（§6）専用とする。製品用の登録には使わない。
- **登録表の所在**: 登録表は機械可読なデータとして `assam/data/runtime_helper_registry.json` に置く（H1で決定。実装は `assam/runtime_helpers.py`）。各エントリは番号（整数）・名前・版・引数・結果・clobber・メモリ効果・status表を持つ。命令集合の登録表（`instruction_registry.json`）とは別ファイルにし、Core v1の命令・trap種別は変えない。

### 2.1 Bitlang Low既存契約との照合

Bitlang Lowのruntime-helper ABI（`docs/runtime-helper-abi.md`、Draft。2026-12-15に読んだ）は、次の操作を**意味**で定める。

- `memory_alloc(byte_count, alignment)`・`memory_try_alloc`・`memory_free`
- trap helper（非復帰）。理由の分類: overflow・division by zero・invalid shift・bounds・invalid conversion・initialization re-entry・allocation failure
- 任意幅の数値・文字列などのhelperは「同じ規則に従う」とだけ書く

同ドラフトは**番号表・版・レジスタ写像・clobber集合を持たない**。ABIは「選ばれたtarget descriptor/runtime profileから得る」と書いている。したがって、Core意味論 §5 にあった「helper番号の意味はBitlang Low ABIに従う」は、現時点では番号を定めていない。本書はこの点を訂正する。番号空間と呼出規約はAssamが定め、各helperの意味は登録時に確定する。Bitlang側の意味が決まっていない操作（割当てなど）には番号を割り当てず、§10のQ15で扱う。

## 3. 呼出規約

- **引数**: `r1`〜`r6`（各64bit）。使わない引数の値は任意で、helperは読まない。
- **結果**: `r1`・`r2`（各64bit）。
- **clobber**: helperが書いてよいレジスタは`r1`・`r2`だけである（clobber集合 ⊆ {r1, r2}）。`r3`〜`r31`は呼出し前後で同じ値を保つ。`r0`は読むと0で、書込みは破棄する（[Core意味論 §1](Core意味論.md)）。
- **status**: 失敗しうるhelperは、`r1`をstatusとして使う。`0`は成功、非0は失敗（値は§2のエントリごとに定める）。失敗のとき`r2`は`0`とする。成功・失敗の区別は`r1`だけで決める（`r2`の値で判定しない）。
- **リンク**: helperは`r31`を書かず、分岐もしない。Coreのコードへ再入しない（`hcall`を入れ子にしない）。
- **メモリ効果**: 各エントリは、読むバイト範囲と書くバイト範囲を引数から決まる式で宣言する。範囲は`[0, memory_bytes)`に収まらなければならない。範囲の計算は折返しを検出する（[Core意味論 §1.1](Core意味論.md)と同じく`ea + w`の折返しを検査する）。
- **検査してからcommit**: helperは、すべての検査を終えてから書込みを行う（PRO-13）。statusが非0のとき、helperはメモリを一切変えない。
- **決定性**: 同じ入力と同じメモリからは同じ結果を返す。時刻・乱数・ホストI/Oに依存しない（v1）。

## 4. 失敗とtrapの状態

| 事象                                       | 結果                                                      | 副作用                    | 判定主体 |
| ------------------------------------------ | --------------------------------------------------------- | ------------------------- | -------- |
| `imm`が登録集合にない                      | `unknown_helper` trap（既存）                             | なし（PRO-13）            | Core     |
| 引数の範囲外・重なり・長さの上限超過       | `status ≠ 0`（エントリの表で定める）                      | なし（検査してからcommit）| helper   |
| helperの内部の失敗（資源不足など）         | `status ≠ 0`                                              | なし                      | helper   |
| 呼出し側がstatusを失敗として扱う           | 通常のCore命令（`brnz`で分岐し、`trap <code>`へ）          | 命令の規則に従う          | lowering |

- **helperは直接trapしない**（v1）。trap種別は固定列挙（PRO-06）で、番号はappend-onlyの互換契約（PRO-19）。helperの失敗のためにtrap種別を増やすと、登録表の版・ISAのtrap符号化（PRO-37）・全実装の変更が必要になる。statusで返せば、これらを変えずに済む。
- **Bitlangのtrap理由**（overflow・bounds等）は、loweringで`explicit`のコードとして運ぶ。コードの割当ては§10のQ17で定める。
- **trap時の状態**: `unknown_helper`とstatus≠0のどちらも、メモリとレジスタを変えない（`r1`・`r2`へのstatus・結果の書込みを除く）。status≠0のときの`r1`・`r2`の値はエントリの表で定める。

## 5. 任意精度整数のdescriptorとzero-payload（責務境界）

- **limb**: 64bitの符号なし語。index 0が最下位。
- **descriptor**: Bitlang backendが定める固定オフセットの構造体（candidate: `data`（アドレス）・`len`（論理limb数）・`cap`（物理容量）・`flags`）。helperはdescriptorのアドレスを引数で受け取る。レイアウトはそのhelperのエントリに書く。v1の試験helper（§6）はdescriptorを使わない。
- **論理indexと物理サイズ**: helperは`len`（論理limb数）で範囲を検査する。ストライドや物理サイズを索引に使わない（[Core意味論 §4](Core意味論.md)のzero-payloadの規則と同じ）。
- **zero-payload**: `len = 0`のとき、`data`は参照しない（無効なアドレスでもよい）。helperはメモリを読み書きせず、有効なら`status = 0`を返す。§6の`assam.test.copy_checked`がこの規則の検証対象である。
- **identity・Ref・借用**: helperはidentityを解釈しない。アドレスを結果として返す場合は、エントリで明示したものに限る。identityの保持と追跡はBitlang backendの責務である。Coreは配列・参照の概念を持たない（[Core意味論 §4](Core意味論.md)）。

## 6. 最小の登録helper（試験用）

ターゲットで検証する最小の集合を2件に絞る。どちらも副作用の有無・失敗・clobberの規則を含む。割当てのように大きい操作は含めない（ヒープの状態が要るため）。

### H-1 `assam.test.add_carry`（番号 `0xFFFF0001`、版 1）

- 引数: `r1 = a`、`r2 = b`（符号なし64bit）
- 結果: `r1 = (a + b) mod 2^64`、`r2 = carry`（`0`または`1`）
- status: なし（常に成功。`r1`は結果であり、statusではない）
- メモリ: 読まず、書きません
- clobber: `r1`・`r2`

### H-2 `assam.test.copy_checked`（番号 `0xFFFF0002`、版 1）

- 引数: `r1 = dst`、`r2 = src`、`r3 = len`（バイト数、`0`以上`256`以下）
- 結果: 成功時は`r1 = 0`、`r2 = len`。失敗時は`r1 = status`、`r2 = 0`。
- status: `0` 成功、`1` `len > 256`、`2` 範囲外、`3` 重なり
  - `2`: `len > 0`のとき`[src, src+len)`または`[dst, dst+len)`が`[0, memory_bytes)`に収まらない（折返しを含む）。
  - `3`: `len > 0`のとき、`src < dst + len`かつ`dst < src + len`（半開区間の交差）が成り立つ（範囲の検査`2`は先に通っている）。
    - 隣接する範囲（`dst = src + len`など）は重ならない。
    - 同一の範囲は重なる。
- 判定順: `len` → 範囲（`src`、`dst`の順）→ 重なり。最初に当たったstatusを返す。
- メモリ: `len > 0`のときだけ、`[src, src+len)`を読み、`[dst, dst+len)`を書く。書込みは全検査の後に1回で行う。statusが非0のとき書込みはない。
- 検証すべき境界: `len = 0`で範囲外のアドレスを渡しても`status = 0`（zero-payload）。`len = 256`は成功。`len = 257`は`status = 1`。
- clobber: `r1`・`r2`。`r3`〜`r6`（引数）は呼出し後も変わらない。

## 7. 検証計画

検証の正本は、参照VMの観測（レジスタ・メモリのsha256・trap）と、共有corpus（[レジストリとconformance §3](レジストリとconformance.md)）です。

### 7.1 参照VM（H1・H2）

- `helpers`を入力に取るCore VMを作る（既定は空。空のときの結果は現行と同じ）。
- corpusに次を追加する（H2で追加済み。ケースは `examples/conformance/cases/core1-helper-*.json` の18件。例: `core1-helper-clobber-add-carry`、`core1-helper-unregistered-copy-checked`、`core1-helper-empty-set`）。
  - 成功: H-1の結果と`carry`（`0`、`1`の両方）。H-2の成功と、結果の`r2`。
  - 未登録: `helpers`に無い番号（既存の`core1-hcall-unregistered`・`core1-hcall-max`で維持）。
  - 不正引数: H-2の`status 1`・`2`・`3`。各ケースで`memory_sha256`を初期値と比べ、書込みが無いことを検査する。あわせて`r1 = status`・`r2 = 0`を検査する。
  - zero-payload: H-2の`len = 0`（範囲外アドレス）。
  - clobber: H-1・H-2の呼出し後の`r3`〜`r31`（`r3`〜`r6`を含む）が呼出し前と同じであること。
  - 失敗の扱い: statusを`brnz`で`trap explicit`へ落とす例（trap種別が`explicit`で、副作用が無いこと）。

### 7.2 必須3ISA（H3）

- ターゲット表（x86-64・ARM64・RISC-V）で`hcall`を§8の写像に従って下ろす。PowerPC64は登録番号の`hcall`を拒否する（§8・§10のQ16）。
- L4（変換の実行等価）の差分検査に、H-1・H-2を含むプログラムを追加する。試験用のhelperの実体（`assam_helper_<番号>`）は、検証ハーネスだけが提供する（製品のruntimeには入れない）。
- x86-64は実機（Linux・CI）の`gcc`・`as`で実行する。試験helperは、Cの駆動部（`DRIVER`）が`assam_helper_<N>`として定義する（SysV）。guestメモリは駆動部の大域変数（先頭番地とメモリ量）で渡す。ローカルのWindows（AMD64）では検査を飛ばす（Cygwinのgccは別のABIのため使わない）。
- ARM64・RISC-Vはエミュレータ（Unicorn）で実行する。helperは`ret`だけの飛び石（stub）に置き、stubの番地へのコードhookで§6の結果を計算してr1・r2（x0/x1・a0/a1）へ書き、呼出し保存でない他のレジスタ（ARM64はx2〜x17、RISC-Vはa2〜a7・t0〜t6）へ目印の値を入れる。guestメモリはhookの閉包で読み書きし、stubのretで戻る。
- 登録集合は検査ごとに与える（H3では`HELPER_SET` = `0xFFFF0001`・`0xFFFF0002`）。集合に無い番号は従来どおり`unknown_helper`に下ろす。参照VMは同じ集合で実行する。
- 検査は、予約資源が変わらないこと、stubが実際に呼ばれた回数、各試験の観測（status・レジスタ・メモリのsha256）でCoreVMと比べる。
- 観測は既存の形式（status・レジスタ・メモリのsha256）で比べる。

### 7.3 corpus形式

- `environment.helpers`（省略可能、番号の配列）をH2で追加した。公開スキーマの未知キー拒否は維持し、このキーだけを省略可能なプロパティとして定義する。Core実行ケースでだけ使い、parseケースとfullプロファイルでは拒否する。
- 既存のケースは変更しない（`helpers`を省略すれば現行と同じ）。
- 外部実装への配布: 外部コマンドのrunnerは、`helpers`対応を宣言（`helpers_supported`）しない限り、このキーを持つケースを流さず、報告の`skipped`に載せる（§10のQ18）。

## 8. ターゲットでの写像（提案）

hcallの写像は、ターゲット表の`abi_helper`（[ターゲット変換](ターゲット変換.md)、シンボル`assam_helper_<番号>`）を使う。呼出しの手順は次のとおり。

1. Coreレジスタの現在値を、写像の既定どおりに置く（レジスタまたはframe slot。[PRO-30](決定ログ.md)）。
2. 引数`r1`〜`r6`の値を、まずすべて一時領域（scratchまたはframe slot）へ読み出す。次に、そのターゲットのhelper引数レジスタへ並べる。引数レジスタが別のCoreレジスタの置き場と重なるため（例: x86-64の`rdx`は第3引数と第2結果を兼ねる）、読出しの前に引数レジスタへ書いてはならない。
3. 呼出し保存レジスタのうち、Coreレジスタに割り当てたものを呼出し前に退避し、呼出し後に復元する（結果`r1`・`r2`を除く）。
4. `assam_helper_<番号>`を呼ぶ（ターゲット固有の呼出し規約。stack整列も含む）。
5. 結果を`r1`・`r2`の写像先へ移す。結果の書戻しは、呼出し後にだけ行う。helperは入力として呼出し時点の値だけを読み、書戻しの順序に依存しない。

| ターゲット | 引数 | 結果 | 注 |
| ---------- | ---- | ---- | -- |
| x86-64（SysV） | `rdi`・`rsi`・`rdx`・`rcx`・`r8`・`r9` | `rax`・`rdx` | frame slotに置いたCoreレジスタから読む |
| ARM64（AAPCS64） | `x0`〜`x5` | `x0`・`x1` | 呼出し保存（`x19`〜`x28`）はhelperが守る |
| RISC-V（psABI） | `a0`〜`a5` | `a0`・`a1` | 同上 |
| PowerPC64 | 対象外 | 対象外 | 登録番号の`hcall`は`unsupported`で拒否する（§10のQ16）。未登録番号は`unknown_helper`のtrapのまま。PowerPC64は試験用のsubset解釈器のままで、実機への変換は対象外 |

試験用のhelperを除く製品のhelperの実体は、ターゲットのruntime（Bitlang側）が提供します。Assamの変換器はそのシンボルを宣言するだけです。

実装（H3）: 下ろしは`assam/translator/helper_abi.py`（`lower_helper_call`・`expand_with_helpers`）にある。出荷する対応表は変えず、空でない集合を渡した試験だけが使う（[決定 PRO-52](決定ログ.md)）。登録集合にある番号の`hcall`が最後の命令にある場合は、VMと同じく副作用の無いinvalid_jump_target trapに下ろす。登録集合に無い番号は、最後の命令でも`unknown_helper`のtrapに下ろす（VMの判定順と同じ）。

実装（H4）: 変換器`MappingExpander`は、登録集合`helpers`（既定は空）を入力に取る。`expand`は、番号が`helpers`にある`hcall`だけを下ろす。下ろす先のターゲットに helper ABI（`has_helper_abi`）が無ければ、最後の命令かどうかにかかわらず`unsupported`（`UnsupportedCoreInstruction`）で拒否する。番号が`helpers`に無い`hcall`と、空の集合は、従来どおり表の`unknown_helper`のtrapに下ろす（[決定 PRO-53](決定ログ.md)）。`expand_instruction`は表だけを使う従来の経路のままである（レジスタ割付けの候補検査が使う）。

例外（custom-fpga-mini-v1）: この出荷表は`hcall`を`unsupported`と宣言している。そのため、未登録番号と空の集合でも、表の`unsupported`エラーが出る（`unknown_helper`のtrapにはならない）。出荷表は変えない（PRO-52）。登録済みの番号は、表の判定より前にABI判定で拒否する（PRO-53）。

## 9. Coreに高水準の意味論を追加しない理由

- Core v1は29命令で固定している（PRO-28・PRO-29）。checked演算・limb演算・割当ては、loweringかhelperの意味で表す（DEC-09）。
- helperは番号の登録で増やせるため、Coreの命令集合とtrap種別を変えずに済む。
- 試験用helperを純粋（副作用なし）または検査後commitに限ると、参照VMと3ISAの差分検査を小さく保てる。
- 割当てのようにヒープの状態を持つ操作は、ターゲットごとの差が大きい。最初の登録helperには選ばない。

## 10. 未決事項

| ID  | 論点 | 推奨 | ブロック |
| --- | ---- | ---- | -------- |
| Q15 | Bitlang Lowの意味helper（割当て・任意幅の数値）に番号を割り当てる規則と、descriptorのレイアウト | Bitlang担当が意味を確定してから、登録表に追加する（番号は不変） | 割当て・数値helperの実装WP。H1〜H4はブロックしない |
| Q16 | 変換器に登録集合を渡す方法。登録番号を含むプログラムを、adapterのないターゲットでどう扱うか | 変換器の入力に登録集合を加え、adapterが無いターゲットでは`unsupported`の診断で拒否する（黙って`unknown_helper`に落とさない）。空の集合ならPRO-43の動作を保つ | H4（解決済み、PRO-53） |
| Q17 | Bitlangのtrap理由（overflow・bounds等）を、Coreのtrapコードへ写す表 | 表は登録表の外に置き、理由ごとに固定のコードを割り当てる。番号は互換契約として追加のみ | trap写像の実装WP |
| Q18 | `helpers`キーを既存のconformance-caseスキーマに追加する方法。第三者の実装が未知キーを拒否する場合 | 省略可能なキーとして追加し、既存ケースは変えない。旧runnerには新ケースを流さない（H2で解決） | H2（解決済み） |

## 11. 実装作業単位（提案）

| WP | 件名 | Issue | 前提 | 内容 |
| -- | ---- | ----- | ---- | ---- |
| H1 | 登録表と参照VMのhelper集合 | #64 | B4, B5 | 登録表（機械可読）、`helpers`入力、H-1・H-2の参照実装。空の集合では現行の動作を保つ |
| H2 | 試験helperのcorpus | #64 | H1 | §7.1のケースと`environment.helpers`のスキーマ追加（Q18） |
| H3 | 3ISAのhcall写像と試験ハーネス | #64 | H1, C2, C4 | §8の写像、ハーネスのhelper実体、L4への追加 |
| H4 | 変換器の登録集合入力とPowerPC64の拒否 | #64 | H3 | Q16。PRO-43の文言を更新する |

作業単位の分割は[実装計画 §2](実装計画.md)に載せる。Q15・Q17は別Issueで扱う（Bitlang側の決定を待つ）。

## 12. 設計案の比較

呼出契約の形について、次の3案を比べました。A案を採用しています。

| 案 | 内容 | 利点 | 欠点 |
| -- | ---- | ---- | ---- |
| A（採用） | 引数は`r1`〜`r6`、結果は`r1`・`r2`に固定する。番号と契約は、命令の登録表と別のJSONに置く | 引数の受渡しにguestメモリを使わないため、純粋なhelperはメモリに触れない。契約が1か所にあり、参照VMと各ISAで共有できる。出荷する対応表を変えない | 引数は6個、結果は2個まで。それを超える入力は、helperごとにメモリ上の構造体（descriptor）で渡す必要がある |
| B | `r1`で引数ブロックのアドレスを渡し、引数と結果をguestメモリに置く | 引数の数に上限がない。引数を増やしても呼出規約が変わらない | すべての呼出しに、ブロックの範囲・重なり・部分書込みの規則が要る。純粋なhelperもメモリ効果を持つ。loweringの命令が増える |
| C | helperごとの引数の割当てを、ターゲット対応表の`abi_helper`に書く | ターゲットごとに自由に割り当てられる | 同じ契約が表の数だけ重複し、食い違いを検出しにくい。出荷表の変更が要り、未登録番号がリンク失敗になる（PRO-43・PRO-52と矛盾） |

A案を採用する理由は、次のとおりです。

- 副作用と失敗の規則（PRO-13・PRO-48）を、最小の範囲で定められます。
- 必須3ISAは、整数引数6個と結果2個をレジスタで扱えます（§8）。
- 引数が足りないhelperは、そのエントリだけで、descriptorのアドレスを引数にできます（§5）。規約全体は変えません。
- 既存の決定（PRO-43、PRO-47〜PRO-53）と矛盾しません。
