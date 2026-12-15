# Core v1 安定化の受け入れ監査

言語: 日本語 | [English](../../en/design/core-v1-stabilization.md)

## 要約

- 目的: Core v1 を安定版と呼ぶための条件、互換性契約、未検証事項を1か所にまとめ、Issue #1・#2・#3・#4・#8・#10・#13 の完了条件を証拠つきで照合する。
- 状態: 監査記録（安定版は宣言しない）。安定版宣言とバージョン番号の確定は管理者承認後に行う。
- 最終確認日: 2026-12-15（`main` の `84ae71d` と本PRのHEADは、比較範囲 `assam` と `tests` で同一。`git diff 84ae71d HEAD -- assam tests` は空。この範囲のコードとテストの確認はこの時点で行った。比較範囲の外は未確認）。
- 関連: [Core意味論](Core意味論.md)、[Core文法とprofile契約](Core文法とprofile契約.md)、[実装計画](実装計画.md)、[決定ログ](決定ログ.md)、[Assam Core Profile](../assam-core.md)、Issue #67。

## 1. 監査の範囲と方法

- 対象: Full と Core v1 の挙動、`assam core run`・`assam json --profile core`・`analyze --profile core-v1`・`from-c` の CLI、C入力変換器の戻り値レジスタ、整数幅の記述、旧Draftの記述。
- 方法: 実コード（`assam/`）と既存テストを読み、文書（README 日英、C入力変換仕様 日英、Core Profile 日英）の記述と照合した。再現コマンドを実行して結果を確認した。
- 検証結果: `python -m pytest -q` は 571 passed・3 skipped（終了コード0）。この監査で行ったコード変更はない。

## 2. 現行のCore v1契約（確定事項）

| 項目 | 現行の契約 | 根拠 |
| --- | --- | --- |
| レジスタ | `r0`〜`r31`、各64bit。`r0` は読むと常に0、書込みは破棄 | DEC-02、`assam/core_vm.py`、`test_r0_reads_zero_and_discards_writes` |
| 整数 | modulo 2^64。符号付きは2の補数解釈 | DEC-03、`test_wrapping_add_and_mul` |
| 64bitを超える意味幅 | Coreの1命令では扱わず、バックエンドが低下させる | DEC-09（Bitlang側の要件は [Core意味論](Core意味論.md) を参照） |
| シフト数 | 下位6bitを使う | `test_bitwise_and_shifts_use_low_six_bits` |
| trap | `div_by_zero` 等の固定列挙（PRO-06）。trap命令自身は宛先を変えない（`test_div_by_zero_trap_has_no_side_effects`）。trap前に完了した命令の効果は残る（実行で確認: `const r1, 7` の後の不正な `jr` trap で `r1 = 7`）。trap後の状態を意味論として確定する記述は、Core意味論（PRO-06）との照合が未了のため未確認（§3の#3に残す） |
| 文字列operand | Core v1 では拒否（`core.profile.disallowed`） | 実行で確認（2026-12-15） |
| 区切り | operandはカンマ必須。空白だけの区切りは `core.syntax.separator` で拒否 | 実行で確認（2026-12-15） |
| 版の印 | `json --profile core` は版`1`の印つきJSON IRを出す。Draft印のIRは移行案内つきで拒否 | `test_draft_marked_ir_and_core_request_are_rejected` |
| C入力変換器 | 出力はCore v1。戻り値は `r1` に置き `halt` で終える。この規約はC変換器のもので、Core意味論の一部ではない | `assam/c_frontend.py`、`examples/sum.core-v1.assam`（実行で `r1 = 42`） |

Full（既定プロファイル）は従来どおり `r0`〜`r31` のレジスタ名を使い、整数は幅の制限がないPython整数である（折返しない）。Full の整数幅の扱いは Core v1 の安定化とは別の論点として扱う。

## 3. Core v1 安定版の受け入れ条件

安定版と見なす条件（[Assam Core Profile](../assam-core.md) のアーキテクチャ変換の受け入れ条件を含む）と、2026-12-15 時点の状態を示す。

| 条件 | 状態 | 根拠・未達の内容 |
| --- | --- | --- |
| x64 対応JSON と変換fixtureの通過 | 満たす | `examples/targets/x86-64-sysv-v1.mapping.json`、`tests/test_target_x86_64.py` |
| ARM64 対応JSON と変換fixtureの通過 | 満たす | `examples/targets/aarch64-a64-v1.mapping.json`、`tests/test_target_aarch64.py` |
| RISC-V 対応JSON と変換fixtureの通過 | 満たす | `examples/targets/riscv64-rv64im-v1.mapping.json`、`tests/test_target_riscv64.py` |
| 通常のCore opcodeの3アーキテクチャ対応、または明示分類 | 満たす | `tools/check_target_tables.py`（CI）。`hcall` は `abi_primitive` として分類 |
| CI/schema検証で対応漏れの通常opcodeを拒否 | 満たす | `.github/workflows/ci.yml` の `check_target_tables.py` |
| 代表プログラムの参照VMと変換先の同等性 | 一部 | x86-64 は実機、ARM64・RISC-V は Unicorn・Keystone の実行で確認（`tests/test_target_x86_64_native.py`、`tests/test_target_emulated.py`）。実機確認は未実施 |
| Bitlang側のGo VM・conformanceとの一致 | 未確認 | Go VM は本リポジトリ外。本リポジトリのconformanceコーパスでの一致のみ確認 |

## 4. Issue の完了条件の照合

判定の記号: 完了候補 = 対応するコードとテストがあり、残る項目が明示されている（クローズは人間が確認する）。未達 = 完了条件の一部が満たされていない。

| Issue | 判定 | 証拠 | 未達・残件 |
| --- | --- | --- | --- |
| #1 文法・profile/version契約 | 完了候補 | 区切りのカンマ必須・小文字・ラベル・レジスタ範囲・版の印（`test_core_parser.py`、`test_core_names.py`、`test_core_v1_pipeline.py`、`core.syntax.separator` と `core.profile.disallowed` の実行確認） | Go側のcanonical出力との一致は未確認 |
| #2 opcode/operand のスキーマ分離 | 完了候補（Python側） | `assam/data/instruction_registry.json`（registry v3）と `test_registry_v3.py`。パーサー・VM・C変換器・解析器が同じ表を参照 | Go VM 側の読込みは本リポジトリ外で未確認 |
| #3 Core ISA の実行意味 | 未達（一部） | `test_core_vm.py` の演算・分岐・メモリ・jal/jr・trap（`test_jal_and_jr_call_return`、`test_little_endian_store_and_extension` 他） | 現時点で確認した未達の理由は `hcall` の helper ABI 表が未定義（v1に登録helperなし）の1点。網羅性は未確認。任意幅の扱いは DEC-09 で方針が確定しており、Core側の未達理由にはしない。低下の具体的な列は §8 の未検証事項 |
| #4 JSON 対応表で3アーキテクチャへ変換 | 完了候補 | 3表と追加の PowerPC64 表・FPGA例の表、loader・expander・coverage（`assam/translator/`）、CI の `check_target_tables.py`、L4 差分検査（`tests/l4_random.py`、PRO-44） | Issue 本文のチェック項目のうち「target encoder boundary」は本監査で個別に照合していない（未確認） |
| #8 条件分岐の不成立時の停止（不具合） | 完了候補 | 再現コード `JumpEqual end 1 2` が `r0 = 42` を返すことを実行で確認。`Je`・`JumpNotEqual`・`Jne` も同じ結果。`test_conditional_branch.py`、`test_core_vm.py::test_untaken_branch_has_no_side_effect` | Go VM・共有conformanceへの追加は本リポジトリ外で未確認 |
| #10 引用文字列の保存（不具合） | 完了候補（Python側） | `a;b`・`123`・`r1` が文字列として保存されることを実行で確認。`tests/test_operand_kinds.py`（引用内の `;`・`#`、数値風・レジスタ風の文字列、往復） | Full の文字列operandの扱いは Core とは別（Coreでは拒否）。Go側の回帰テストは未確認 |
| #13 CI gate | 完了候補 | `.github/workflows/ci.yml`（Python 3.10・3.12、pytest、compileall・import、ruff format（変更ファイル）、conformance、package smoke、文書の対訳検査、Core文書検査、repo_checks、target table 検査） | linter と型検査は未採用（Issue の任意項目を含む）。CI の実行結果は本PRで確認する |

## 5. 旧Draftの記述の扱い

旧Draft Core（PascalCaseをCoreとして扱う版）は、次の2つに分けて書く。

- 歴史的記録（変更しない）: [開発予定](../開発予定.md) の Phase 1 の記録、[決定ログ](決定ログ.md) の PRO-17・PRO-46（削除の判断と範囲）、[実装計画](実装計画.md) の Draft 削除の範囲。
- 現行契約: `json --profile core`（Core v1 入力）は受け付ける。`run --profile core`・`analyze --profile core`・`--core-version draft` と Draft 印のIRは移行案内つきで拒否する（`assam/profile.py` の `DRAFT_REMOVED_MESSAGE`）。Draft のsourceは Core v1 の構文へ書き換えが必要で、自動変換はない。

## 6. 互換性契約（Core v1 の変更規則）

安定版を宣言する前から、次の規則を適用する。

- Core v1 の命令名・operand種別・trap列挙・r0 の意味は、変更するなら決定ログに新しいPROを追加し、設計書を同じPRで更新する。
- C入力変換器の `r1` 規約はCore意味論ではない。変換器だけの変更として扱い、Core v1 の仕様変更とは分けて記録する。
- Full の挙動（PascalCase、大小文字を区別しない綴り、空白区切り、整数幅の扱い）は互換性のため維持する。Full の変更は Core v1 の契約に影響させない。
- 版番号（`1` の次の版、リリース番号）は確定していない。確定は管理者承認後に行う。
- 未達・一部・未確認の項目を残したまま安定版を依頼する場合、受け入れる判断者は管理者とし、受け入れた項目・理由・判断者・日時・対象範囲をこの文書の §7 に追記する。

## 7. 安定版宣言の前提

- 次の条件がすべて満たされたとき、管理者に安定版宣言を依頼できる: 上の3章と4章の「未達」「一部」「未確認」の項目が解消されているか、残件を理由つきで受け入れた記録があること。
- 本監査は、安定版を宣言しない。Issue の close も人間の確認後に行う。

## 8. 未検証事項

- Go の Bitlang VM が Core v1 canonical text と JSON IR を読み、本リポジトリの conformance コーパスと一致するか（本リポジトリ外）。
- ARM64・RISC-V の変換結果の実機実行（現状は Unicorn・Keystone のエミュレーションのみ）。
- `hcall` の helper ABI 表（Bitlang Low 側で定義する想定）。
- Issue #4 の「target encoder boundary」の個別照合。
- linter・型検査の採用の要否。
- 64bitを超える意味幅を Bitlang Low がどう低下させるかの具体的な列（DEC-09 の方針のみ確定）。
