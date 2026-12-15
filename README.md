# ASSAM

言語: 日本語 | [English](README.en.md)

ASSAM (Assembly Abstract Machine) のPythonリファレンス実装です。

現在は、テキスト構文、JSON IR、基本VM、デバッガー、仮想端末バスを実装しています。

```python
from assam import VM, parse_program
program = parse_program("Move r0 2\nAdd r1 r0 3\nHalt")
print(VM(program).run()["r1"])
```

`VM.run(max_steps=N)` と `Debugger.continue_execution(max_steps=N)` は1回の呼び出しで実行する命令数を制限します。ちょうどN命令目で `Halt` した場合は成功します。未停止で上限に達するとVMは `VMError`、デバッガーは `RuntimeError` を送出します。`N=0` は未停止なら実行せず上限超過、停止済みなら状態を返します。負数や整数以外（boolを含む）は実行前に `ValueError` で拒否します。

現行VMの `Add`・`Subtract`・`Multiply` は右辺が即値またはレジスタ値の `0` でも実行できます。`Divide`・`Modulo` の0除算は `VMError` です。Full VMの整数は幅の制限がないPython整数で、折返しません。Core v1の整数は64bit・modulo 2^64で、符号付き命令は2の補数として解釈します（DEC-02・DEC-03）。64bitを超える意味幅は、1命令ではなくバックエンドが低下させます（DEC-09）。

CLI:

```text
python -m assam.cli run program.assam
python -m assam.cli core run core-v1.assam
python -m assam.cli json program.assam -o program.json
python -m assam.cli json core-v1.assam --profile core -o core-v1.json
python -m assam.cli run program.json --json
python -m assam.cli from-c examples/sum.c -o examples/sum.core-v1.assam
python -m assam.cli core run examples/sum.core-v1.assam
python -m assam.cli analyze examples/sum.assam
python -m assam.cli analyze examples/sum.assam --format json
python -m assam.cli analyze core-v1.assam --profile core-v1
```

`core` は Core v1 の検証プロファイルです。`json --profile core` はCore v1の構文を厳格に検証して版`1`の印つきJSON IRを出力し、実行は `assam core run`、解析は `analyze --profile core-v1` を使います。以前のDraft Core（PascalCaseをCoreとして扱う版）は廃止し、指定すると移行案内を出して拒否します。Parser、VM、C入力変換器、静的解析器が共通の[命令レジストリ](assam/data/instruction_registry.json)（schema v3）を参照します。x86-64・ARM64・RISC-V・PowerPC64の対応表は `examples/targets/` にあり、`python tools/check_target_tables.py` が網羅を検査します（意味の同等性は証明しません）。[JSON IR全体のSchema](assam/data/program-ir-v2.schema.json)とCore印の[Schema](assam/data/assam-core-profile-v1.schema.json)も同梱しています。印のない従来JSONは従来どおりFullとして扱います。現在の範囲と設計条件は [Assam Core Profile](doc/jp/assam-core.md) を参照してください。

JSON IR読込時にはラベル名と命令添字の型・範囲を検査し、不正な表を実行前に `ValueError` で拒否します。詳細は [命令セット仕様](doc/jp/命令セット仕様.md) を参照してください。

fullプロファイルの端末命令では、未登録端末・重複登録・未接続送信を `VMError` で報告し、命令位置、ソース行（ある場合）、命令名、失敗理由を示します。失敗した不正操作は端末バスの状態を変更しません。想定外の内部 `KeyError` は端末操作エラーとして偽装しません。

`from-c` はC全体をコンパイルする機能ではありません。`int main` 内の整数変数、初期化、代入、`+ - * / %`、括弧、単項符号、最後の `return` をASSAMへ変換します。分岐、ループ、関数呼び出し、ポインタ、型変換は対象外です。出力はCore v1のcanonical textで、戻り値は `r1` に置き `halt` で終えます（`r0` はv1で常に0です。この規約はC変換器のもので、Core意味論の一部ではありません）。`examples/sum.core-v1.assam` は `examples/sum.c` の出力で、実行すると `r1 = 42` になります。

対応範囲と制約は [C入力変換仕様](doc/jp/C入力変換仕様.md) を参照してください。`examples/sum.c` と `examples/sum.core-v1.assam` は変換例です。`examples/sum.assam` は Full 形式のサンプルです。

仕様・開発資料は [日本語ドキュメント](doc/jp/README.md) または [English documentation](doc/en/README.md) から参照できます。

## リリース成果物の検証

リリースのwheel・sdist・適合性コーパス（`assam-conformance-X.Y.Z.tar.gz`）・`SHA256SUMS`には、GitHub Actions（OIDC）によるkeylessなArtifact Attestationが付きます。秘密鍵は使いません。独立した実行ファイル・installer・container imageは配布していません（配布物はPython成果物と適合性コーパスのみです）。GitHub CLIで次のように検証してください（`X.Y.Z`は版）。

```text
gh attestation verify assam-X.Y.Z-py3-none-any.whl --repo tomiya7688/Assam
gh attestation verify assam-X.Y.Z.tar.gz --repo tomiya7688/Assam
gh attestation verify assam-conformance-X.Y.Z.tar.gz --repo tomiya7688/Assam
gh attestation verify SHA256SUMS --repo tomiya7688/Assam
sha256sum -c SHA256SUMS
```

成果物と`SHA256SUMS`は同じReleaseから取得し、先に各attestationを検証してから`sha256sum -c`を実行してください。どれか1つでも失敗した成果物は使わないでください。設計は [配布と供給網](doc/jp/設計/配布と供給網.md) にあります。
