# 既存の作問ツールの比較（rime / kuroe）

2026-12-16 調査。両方のリポジトリを clone してソースを読んだ。インストールして実行はしていない。

## 概要

| | rime | kuroe |
|---|---|---|
| リポジトリ | https://github.com/icpc-jag/rime | https://github.com/polylogK/kuroe |
| 言語 / 入れ方 | Python, `pip install rime` | Rust, `cargo install kuroe` |
| 開発状況 | 細々と続いている。最終コミット 2026-09。PyPI の最新は 2.2.1（2024-09） | 止まっている。コミットは 2024-12〜2025-01 だけ。0.1.0 のみ |
| 設定 | `PROJECT` / `PROBLEM` / `SOLUTION` / `TESTSET`（どれも Python として exec される） | なし（コマンドの引数で全部渡す） |
| 解の期待判定 | あり（`challenge_cases`, plus の `expected_verdicts([WA, TLE])`） | なし |
| testlib | validator / generator / checker すべて使える | validator と checker（testlib の引数順） |
| 部分点 | あり（`subtask_testset`, `expected_score`） | なし |
| リアクティブ | KUPC 形式のみ。yukicoder とは形式が違う | なし |
| メモリ制限 / MLE | なし（issue #68） | なし |
| 問題文 | 扱わない | 扱わない |
| yukicoder 出力 | なし（AtCoder / DOMjudge / AOJ はある） | なし |
| 機械向けの出力 | なし（色付きテキスト。summary.md は作れる） | なし（表を表示するだけ）。失敗しても exit 0 |

補足:
- rime のジェネレータを yukicoder と共有するには https://github.com/riantkb/testlib_for_yukicoder（`-DIS_NOT_YUKICODER`）で吸収するのが定番。
- yukicoder 側にもサーバー上で動く validator、ジェネレータ、提出 API がある（[yukicoder.md](yukicoder.md)）。

## どちらを使っても自分で書く必要があるもの

1. **yukicoder への同期**: テストケース（sha256 で差分だけ）、問題文、checker、validator、部分点の設定。
2. **問題文の処理**: 制約の値を 1 か所に書き、問題文・validator・generator で共有する仕組みと、表記の検査。
3. **checker の変換**: testlib 形式の checker を yukicoder のスペシャルジャッジ形式（提出の出力が stdin に来る）に合わせる。
4. **機械が読める結果**: エージェントが自分で直せるように、JSON で結果を返す仕組み。
5. **yukicoder 上での確認**: 提出 API で全解を提出し、期待判定と合うかを確かめる。

## 選択肢

### A. rime をローカルの検証エンジンにして、周りを自作する

- 良い点: 解の期待判定、キャッシュ、並列実行、部分点がすでにある。日本の作問コミュニティで実績がある。
- 悪い点:
  - 設定が Python の exec なので、エージェントが書き間違えると Python の例外で落ちる。
  - 出力がテキストだけなので、結果をパースする必要がある。
  - MLE を検出できない。
  - リアクティブの形式が yukicoder と合わない。
  - リリースが 2024 年で止まっている。

### B. rime の設計を参考に、小さな runner を自作する

- 良い点:
  - 最初から JSON で結果を返し、yukicoder のジャッジ形式（checker の引数、リアクティブ）に合わせられる。
  - 設定を TOML にして検査しやすくできる。
- 悪い点: 期待判定の照合、キャッシュ、並列実行を自分で書いて保守する必要がある。ただし核になる部分は数百行程度の見込み。

### 推奨（たたき台）

**B（自作）** を推す。理由:
- 上の 1〜5 はどちらでも書くことになり、rime が肩代わりしてくれるのは「全解を全ケースで回して期待判定と照合する」部分だけ。
- rime の弱点（機械向けの出力がない、MLE を検出できない、リアクティブの形式が違う）は、まさにエージェントに回させる部分に当たる。
- 最終的な確認は yukicoder 上の validator と提出 API でもできるので、ローカルの runner は軽くてよい。

ただし、ディレクトリ構成と解の期待判定の書き方は rime に寄せる。rime に慣れた人が迷わないようにし、必要になったら rime 用の設定を出力できる余地を残す。

kuroe は機能が足りず、開発も止まっているので土台にはしない。

## 追記: 過去の OUPC で使っていたツール

- OUPC2023 と OUPC2024 では、問題文に **statements-manager**、テストに **Rime** を使っていた（各リポジトリの README.md より）。
- statements-manager は `problem.toml` の制約を `{@constraints.MAX_N}` で問題文に埋め込み、サンプルを `{@samples.all}` で挿入する。上の「自分で書く必要があるもの」の 2 はこれでかなり賄える。
- OUPC のメンバーが Rime と statements-manager に慣れていることは、A を選ぶ理由になる。
- 論点: 問題文は statements-manager を使い続けるか、同じ記法（`{@constraints.*}` / `{@samples.all}`）を自作ツールで再実装するか。statements-manager の yukicoder 対応と現在の開発状況は未調査。

## 結論（2026-12-16）

自作する（B）。rime、kuroe、statements-manager はどれも使わない。
- Rime に慣れたメンバーはもう少なく、2025 年は Polygon を使った。
- 作業の大半を AI にさせるので、JSON で結果を返すなど、AI が扱いやすい形を優先する。
- ディレクトリ構成と期待判定の書き方は rime に寄せる。
